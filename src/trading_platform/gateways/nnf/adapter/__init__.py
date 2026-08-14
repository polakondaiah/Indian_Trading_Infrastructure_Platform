"""NNF adapter.

Implements :class:`ExecutionGateway` semantics on top of the NNF codec.

Two transports are supported:

- :class:`OfflineTransport` captures encoded packets without a network. The
  adapter is fully testable and assigns exchange order numbers locally; this
  is the isolated unit-test path.
- :class:`LoopbackTransport` exchanges real frames with a
  :class:`FakeExchangeServer` over TCP on 127.0.0.1. In this mode the adapter
  completes the sign-on handshake, awaits order confirmations, and validates
  cancellations/modifications against the exchange's order state.

No live NSE connectivity is implemented.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from trading_platform.domain.models import OrderRequest
from trading_platform.gateways.base import ExecutionGateway, OrderRejectedError
from trading_platform.gateways.nnf.loopback import LoopbackTransport
from trading_platform.gateways.nnf.protocol.codec import decode, encode
from trading_platform.gateways.nnf.protocol.messages import (
    MESSAGE_HEADER,
    OrderCancellationConfirmationMessage,
    OrderCancellationRejectMessage,
    OrderConfirmationMessage,
    OrderErrorMessage,
    OrderModificationConfirmationMessage,
    OrderModificationRejectMessage,
    SignOnMessage,
)
from trading_platform.gateways.nnf.protocol.validation import (
    map_order_cancellation,
    map_order_entry,
    map_order_modification,
)


@dataclass
class OfflineTransport:
    """Captures encoded packets for offline testing (no network)."""

    sent: list[bytes] = field(default_factory=list)

    async def send(self, packet: bytes) -> None:
        self.sent.append(packet)

    async def receive(self) -> bytes:
        raise RuntimeError("OfflineTransport has no incoming frames")

    def clear(self) -> None:
        self.sent.clear()


class NNFAdapter(ExecutionGateway):
    """ExecutionGateway implemented over the NNF protocol codec.

    Because the NNF wire protocol carries its own order numbering, this
    adapter keeps a mapping between platform order ids and NNF order numbers.
    """

    def __init__(
        self,
        *,
        user_id: int = 10001,
        password: str = "",
        broker_id: str = "BR001",
        transport: OfflineTransport | LoopbackTransport | None = None,
    ) -> None:
        self._user_id = user_id
        self._password = password
        self._broker_id = broker_id
        self._transport = transport or OfflineTransport()
        self._order_numbers: dict[str, int] = {}
        self._requests: dict[str, OrderRequest] = {}
        self._next_number = 1
        self._session_active = False

    async def connect(self) -> None:
        """Establish an NNF session.

        With an offline transport the sign-on packet is emitted and the
        session is considered active. With the loopback transport the full
        handshake completes only once SIGN_ON_REQUEST_OUT (2301) is received.
        """
        signon = SignOnMessage(
            header=MESSAGE_HEADER(
                transaction_code=2300,
                alpha_char="  ",
                message_length=278,
            ),
            user_id=self._user_id,
            password=self._password,
            broker_id=self._broker_id,
        )
        await self._transport.send(encode(signon))
        if isinstance(self._transport, LoopbackTransport):
            await self._await_response(2301)
        self._session_active = True

    async def disconnect(self) -> None:
        self._session_active = False
        if isinstance(self._transport, LoopbackTransport):
            await self._transport.close()

    @property
    def is_connected(self) -> bool:
        return self._session_active

    async def submit_order(self, request: OrderRequest) -> str:
        if not self._session_active:
            raise RuntimeError("NNF session is not established")
        order_entry = map_order_entry(request)
        if isinstance(self._transport, LoopbackTransport):
            return await self._submit_loopback(request, order_entry)
        order_number = self._next_number
        self._next_number += 1
        self._order_numbers[request.client_order_id] = order_number
        self._requests[request.client_order_id] = request
        await self._transport.send(encode(order_entry))
        return f"NNF-{order_number:010d}"

    async def _submit_loopback(self, request: OrderRequest, order_entry: object) -> str:
        await self._transport.send(encode(order_entry))
        while True:
            header, message = await self._receive_frame()
            if isinstance(message, OrderErrorMessage):
                raise OrderRejectedError(
                    f"NNF order error (code {header.error_code}): {message.reason_code}"
                )
            if isinstance(message, OrderConfirmationMessage):
                order_number = int(message.order_number)
                self._next_number = max(self._next_number, order_number + 1)
                self._order_numbers[request.client_order_id] = order_number
                self._requests[request.client_order_id] = request
                return f"NNF-{order_number:010d}"
            # Ignore unrelated frames (e.g. heartbeat echoes) and keep waiting.

    async def cancel_order(self, order_id: str) -> None:
        order_number = self._resolve_order_number(order_id)
        if order_number is None:
            raise ValueError(f"unknown order id: {order_id}")
        if isinstance(self._transport, LoopbackTransport):
            request = self._request_for(order_id)
            message = map_order_cancellation(
                request, order_number=order_number
            )
            await self._transport.send(encode(message))
            while True:
                header, response = await self._receive_frame()
                if isinstance(response, OrderCancellationConfirmationMessage):
                    return
                if isinstance(response, OrderCancellationRejectMessage):
                    raise OrderRejectedError(
                        f"NNF cancel rejected (code {header.error_code}): "
                        f"{response.reason_code}"
                    )

    async def modify_order(
        self, order_id: str, *, quantity: int | None, price: Decimal | None
    ) -> None:
        order_number = self._resolve_order_number(order_id)
        if order_number is None:
            raise ValueError(f"unknown order id: {order_id}")
        if isinstance(self._transport, LoopbackTransport):
            request = self._request_for(order_id)
            modified_request = request.model_copy(
                update={
                    "quantity": quantity if quantity is not None else request.quantity,
                    "price": price if price is not None else request.price,
                }
            )
            message = map_order_modification(
                modified_request, order_number=order_number
            )
            await self._transport.send(encode(message))
            while True:
                header, response = await self._receive_frame()
                if isinstance(response, OrderModificationConfirmationMessage):
                    return
                if isinstance(response, OrderModificationRejectMessage):
                    raise OrderRejectedError(
                        f"NNF modify rejected (code {header.error_code}): "
                        f"{response.reason_code}"
                    )

    async def get_open_orders(self) -> list[str]:
        return list(self._order_numbers.keys())

    async def get_positions(self) -> dict[str, int]:
        return {}

    # ------------------------------------------------------------------ utils

    def _resolve_order_number(self, order_id: str) -> int | None:
        if order_id.startswith("NNF-"):
            try:
                return int(order_id[4:])
            except ValueError:
                return None
        return self._order_numbers.get(order_id)

    def _request_for(self, order_id: str) -> OrderRequest:
        if order_id.startswith("NNF-"):
            # Reverse map exchange order number -> platform client order id.
            number = self._resolve_order_number(order_id)
            for client_order_id, order_number in self._order_numbers.items():
                if order_number == number:
                    return self._requests[client_order_id]
            raise ValueError(f"unknown order id: {order_id}")
        request = self._requests.get(order_id)
        if request is None:
            raise ValueError(f"unknown order id: {order_id}")
        return request

    async def _receive_frame(self) -> tuple[MESSAGE_HEADER, object]:
        raw = await self._transport.receive()
        return decode(raw)

    async def _await_response(self, transcode: int) -> tuple[MESSAGE_HEADER, object]:
        while True:
            header, message = await self._receive_frame()
            if header.transaction_code == transcode:
                return header, message

    def sent_packets(self) -> list[bytes]:
        return list(self._transport.sent)

    def clear(self) -> None:
        self._transport.clear()
        self._order_numbers.clear()
        self._requests.clear()
        self._next_number = 1