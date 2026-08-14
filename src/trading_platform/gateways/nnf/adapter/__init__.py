"""Offline NNF adapter.

Implements :class:`ExecutionGateway` semantics on top of the NNF codec.
An ``OfflineTransport`` captures encoded packets without a network; the
adapter is therefore fully testable and the same code path can later be
pointed at a real NNF socket by swapping the transport.

No live NSE connectivity is implemented in this phase.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from trading_platform.domain.models import OrderRequest
from trading_platform.gateways.base import ExecutionGateway
from trading_platform.gateways.nnf.protocol.codec import encode
from trading_platform.gateways.nnf.protocol.messages import (
    MESSAGE_HEADER,
    SignOnMessage,
)
from trading_platform.gateways.nnf.protocol.validation import map_order_entry


@dataclass
class OfflineTransport:
    """Captures encoded packets for offline testing."""

    sent: list[bytes] = field(default_factory=list)

    async def send(self, packet: bytes) -> None:
        self.sent.append(packet)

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
        transport: OfflineTransport | None = None,
    ) -> None:
        self._user_id = user_id
        self._password = password
        self._broker_id = broker_id
        self._transport = transport or OfflineTransport()
        self._order_numbers: dict[str, int] = {}
        self._next_number = 1
        self._session_active = False

    async def connect(self) -> None:
        """Send an NNF sign-on request to establish the session."""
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
        self._session_active = True

    async def disconnect(self) -> None:
        self._session_active = False

    @property
    def is_connected(self) -> bool:
        return self._session_active

    async def submit_order(self, request: OrderRequest) -> str:
        if not self._session_active:
            raise RuntimeError("NNF session is not established")
        order_entry = map_order_entry(request)
        order_number = self._next_number
        self._next_number += 1
        self._order_numbers[request.client_order_id] = order_number
        await self._transport.send(encode(order_entry))
        return f"NNF-{order_number:010d}"

    async def cancel_order(self, order_id: str) -> None:
        if order_id not in self._order_numbers:
            raise ValueError(f"unknown order id: {order_id}")

    async def modify_order(
        self, order_id: str, *, quantity: int | None, price: Decimal | None
    ) -> None:
        if order_id not in self._order_numbers:
            raise ValueError(f"unknown order id: {order_id}")

    async def get_open_orders(self) -> list[str]:
        return list(self._order_numbers.keys())

    async def get_positions(self) -> dict[str, int]:
        return {}

    def sent_packets(self) -> list[bytes]:
        return list(self._transport.sent)

    def clear(self) -> None:
        self._transport.clear()
        self._order_numbers.clear()
        self._next_number = 1