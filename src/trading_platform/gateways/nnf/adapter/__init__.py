"""NNF adapter.

Implements :class:`ExecutionGateway` semantics on top of the NNF codec.

Two transports are supported:

- :class:`OfflineTransport` captures encoded packets without a network. The
  adapter is fully testable and assigns exchange order numbers locally; this
  is the isolated unit-test path.
- :class:`LoopbackTransport` exchanges real frames with a
  :class:`FakeExchangeServer` over TCP on 127.0.0.1. In this mode the adapter
  completes the sign-on handshake, awaits order confirmations, and validates
  cancellations/modifications against the exchange's order state. A background
  pump task reads inbound frames so unsolicited messages (trade confirmations,
  heartbeat echoes) never steal a frame that a request/response call is
  waiting for. Trade confirmations are dispatched to an ``on_execution``
  callback exactly like the paper gateway.

No live NSE connectivity is implemented.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from decimal import Decimal

from trading_platform.domain.models import Execution, OrderRequest
from trading_platform.gateways.base import ExecutionGateway, OrderRejectedError
from trading_platform.gateways.nnf.loopback import LoopbackTransport
from trading_platform.gateways.nnf.protocol.codec import decode, encode
from trading_platform.gateways.nnf.protocol.messages import (
    MESSAGE_HEADER,
    BroadcastContMessage,
    DownloadDataMessage,
    DownloadHeaderMessage,
    DownloadTrailerMessage,
    HeartbeatMessage,
    MessageDownloadRequest,
    OrderCancellationConfirmationMessage,
    OrderCancellationRejectMessage,
    OrderConfirmationMessage,
    OrderErrorMessage,
    OrderModificationConfirmationMessage,
    OrderModificationRejectMessage,
    SignOnMessage,
    TradeConfirmationMessage,
)
from trading_platform.gateways.nnf.protocol.validation import (
    map_order_cancellation,
    map_order_entry,
    map_order_modification,
    map_trade_confirmation,
)
from trading_platform.gateways.nnf.transport import TcpTransport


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


#: Sentinel pushed by the pump task when the session is torn down, unblocking
#: any waiter on the response queue.
_PUMP_STOP: object = object()

#: Socket-based transports that drive the pump and the request/response flow.
#: :class:`LoopbackTransport` talks to the fake exchange; :class:`TcpTransport`
#: is the real direct-interface socket. Both speak the same async surface.
_SOCKET_TRANSPORTS = (LoopbackTransport, TcpTransport)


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
        transport: OfflineTransport | LoopbackTransport | TcpTransport | None = None,
        transport_factory: Callable[[], Awaitable[LoopbackTransport | TcpTransport]] | None = None,
        on_execution: Callable[[Execution], Awaitable[object]] | None = None,
        heartbeat_interval_seconds: float | None = None,
    ) -> None:
        self._user_id = user_id
        self._password = password
        self._broker_id = broker_id
        self._transport = transport or OfflineTransport()
        self._transport_factory = transport_factory
        self._on_execution = on_execution
        self._order_numbers: dict[str, int] = {}
        self._requests: dict[str, OrderRequest] = {}
        self._next_number = 1
        self._session_active = False
        self._sequence = 0
        self._pending: asyncio.Queue[tuple[MESSAGE_HEADER, object] | object] = (
            asyncio.Queue()
        )
        self._pump_task: asyncio.Task[None] | None = None
        self._heartbeat_task: asyncio.Task[None] | None = None
        self._heartbeat_interval_seconds = heartbeat_interval_seconds
        #: Monotonic timestamp of the most recent inbound frame (session liveness).
        self._last_activity = time.monotonic()
        #: Next expected direct-interface sequence number (gap detection).
        self._expected_sequence = 1
        #: True while a DR-45 start-of-outage (5294, status=1) has been
        #: received and no matching end-of-outage (status=0) has arrived.
        self._outage_active = False

    def set_execution_handler(
        self, handler: Callable[[Execution], Awaitable[object]]
    ) -> None:
        """Register the callback that receives unsolicited trade executions."""
        self._on_execution = handler

    async def connect(self) -> None:
        """Establish an NNF session.

        With an offline transport the sign-on packet is emitted and the
        session is considered active. With the loopback transport the pump is
        started and the full handshake completes once SIGN_ON_REQUEST_OUT
        (2301) is received.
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
        if isinstance(self._transport, _SOCKET_TRANSPORTS):
            self._pump_task = asyncio.create_task(self._pump())
            try:
                await self._await_response(2301)
            except BaseException:
                await self._stop_pump()
                raise
        self._session_active = True
        self._last_activity = time.monotonic()
        if self._heartbeat_interval_seconds is not None:
            self._heartbeat_task = asyncio.create_task(self._heartbeat_loop())

    async def disconnect(self) -> None:
        self._session_active = False
        await self._stop_heartbeat()
        if isinstance(self._transport, _SOCKET_TRANSPORTS):
            await self._stop_pump()
            await self._transport.close()

    @property
    def is_connected(self) -> bool:
        return self._session_active

    @property
    def outage_active(self) -> bool:
        """True while a DR-45 start-of-outage is outstanding (Ch 12)."""
        return self._outage_active

    @property
    def last_activity(self) -> float:
        """Monotonic timestamp of the most recent inbound frame."""
        return self._last_activity

    async def reconnect(self) -> None:
        """Re-establish the NNF session after a dropped connection.

        Requires a ``transport_factory`` so a fresh socket can be opened.
        Stops the pump and heartbeat, closes the old transport, reconnects,
        re-signs-on and resumes gap-detection from the previously advanced
        watermark (recovering any messages missed while down). After the
        re-sign-on it also pulls the journal from the watermark so nothing
        sent while the member was disconnected is lost (DR-45 / Ch 11).
        """
        if self._transport_factory is None:
            raise RuntimeError("reconnect requires a transport_factory")
        # Journal point before dropping the old session: everything the
        # exchange sent strictly after this watermark is replayed on reconnect
        # (DR-45 / Ch 11), including messages broadcast while we were down.
        watermark = max(0, self._expected_sequence - 1)
        await self._stop_heartbeat()
        if isinstance(self._transport, _SOCKET_TRANSPORTS):
            await self._stop_pump()
            with contextlib.suppress(Exception):
                await self._transport.close()
        self._session_active = False
        transport = await self._transport_factory()
        await transport.connect()
        self._transport = transport
        await self.connect()
        if isinstance(self._transport, _SOCKET_TRANSPORTS):
            # Recover anything missed while disconnected: replay the journal
            # from the pre-reconnect watermark and dispatch it through the
            # normal recovered-message path. The DR replay is best-effort; the
            # next live frame still triggers gap recovery if this pull fails.
            with contextlib.suppress(Exception):
                await self.retransmit(watermark)
    async def submit_order(self, request: OrderRequest) -> str:
        if not self._session_active:
            raise RuntimeError("NNF session is not established")
        order_entry = map_order_entry(request)
        if isinstance(self._transport, _SOCKET_TRANSPORTS):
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
            # Ignore unrelated frames and keep waiting.

    async def cancel_order(self, order_id: str) -> None:
        order_number = self._resolve_order_number(order_id)
        if order_number is None:
            raise ValueError(f"unknown order id: {order_id}")
        if isinstance(self._transport, _SOCKET_TRANSPORTS):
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
        if isinstance(self._transport, _SOCKET_TRANSPORTS):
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

    # ------------------------------------------------------------------ pump

    async def _pump(self) -> None:
        """Background reader: dispatches unsolicited frames, queues the rest.

        Trade confirmations (unsolicited fills) are converted to domain
        Executions and delivered to ``on_execution``. Heartbeat echoes are
        dropped. Message download records (7011/7021/7031) are queued for the
        retransmission consumer (:meth:`retransmit`) to process. Every other
        frame is queued for a request/response call.

        With a sequence-carrying transport (:class:`~.TcpTransport`) a gap in
        the inbound sequence is detected and automatically recovered: the
        DOWNLOAD_REQUEST stream is read inline from the transport before the
        triggering frame is processed.
        """
        try:
            while True:
                raw = await self._transport.receive()
                self._last_activity = time.monotonic()
                header, message = decode(raw)
                # Download stream records use a reserved sequence (0) and must
                # not be fed into the gap-detection watermark.
                if isinstance(message, DownloadDataMessage):
                    await self._pending.put((header, message))
                    continue
                if isinstance(message, (DownloadHeaderMessage, DownloadTrailerMessage)):
                    await self._pending.put((header, message))
                    continue
                if (
                    isinstance(self._transport, TcpTransport)
                    and await self._recover_if_gap()
                ):
                    # A gap was recovered and the replay stream already
                    # delivered the triggering frame; skip re-dispatching it.
                    continue
                if isinstance(message, TradeConfirmationMessage):
                    await self._dispatch_fill(header, message)
                elif isinstance(message, BroadcastContMessage):
                    # DR-45 (spec Ch 12): status=1 is a start-of-outage, status=0
                    # the end. A start-of-outage clears all outstanding orders at
                    # the member's end because the exchange cancels them without
                    # confirmation; the outage flag stays set until the end-of-
                    # outage message arrives.
                    self._outage_active = message.status == 1
                    if self._outage_active:
                        self._order_numbers.clear()
                        self._requests.clear()
                elif header.transaction_code == 23506:
                    continue  # heartbeat echo; nothing to action
                else:
                    await self._pending.put((header, message))
        except (ConnectionError, RuntimeError):
            pass
        finally:
            self._session_active = False
            self._pending.put_nowait(_PUMP_STOP)

    async def _recover_if_gap(self) -> bool:
        """Detect a direct-interface sequence gap and recover the missed range.

        The direct-interface sequence increments by one for every message the
        exchange sends. When a frame arrives whose sequence is greater than the
        next expected one, the missed messages are requested via
        DOWNLOAD_REQUEST and dispatched through :meth:`_dispatch_recovered`.
        The download stream is read directly from the transport (the pump is
        the sole reader), not from the shared response queue.

        Returns ``True`` when a gap was recovered; the pump must then skip the
        triggering frame because the replay stream already delivered it.
        """
        assert isinstance(self._transport, TcpTransport)
        sequence = self._transport.last_received_sequence
        if sequence is None:
            return False
        if sequence <= self._expected_sequence:
            # In order: advance the watermark past the frame just received.
            self._expected_sequence = sequence + 1
            return False
        # Gap detected: sequences ``expected..sequence`` are missing or the
        # exchange is replaying them now. Request everything from the next
        # expected one; the exchange replies with HEADER_RECORD (7011),
        # MESSAGE_RECORD (7021) per missed message and TRAILER_RECORD (7031).
        # Dispatch each recovered inner packet, then advance the watermark past
        # the triggering frame (already delivered by the replay stream).
        request = MessageDownloadRequest(
            header=MESSAGE_HEADER(
                transaction_code=7000,
                message_length=48,
                alpha_char="\x01 ",
            ),
            sequence_number=max(0, self._expected_sequence - 1),
        )
        await self._transport.send(encode(request))
        while True:
            raw = await self._transport.receive()
            header, message = decode(raw)
            if isinstance(message, DownloadTrailerMessage):
                break
            if isinstance(message, DownloadDataMessage):
                await self._dispatch_recovered(message.payload)
            # HEADER_RECORD (7011) and any unrelated frames are skipped.
        self._expected_sequence = sequence + 1
        return True

    async def _dispatch_recovered(self, payload: bytes) -> None:
        """Process one recovered MESSAGE_RECORD (7021) inner packet.

        The inner packet is decoded and handled as if it had just arrived on
        the wire: fills are dispatched, heartbeat echoes dropped, everything
        else queued for a request/response call.
        """
        if not payload:
            return
        inner_header, inner_message = decode(payload)
        if isinstance(inner_message, TradeConfirmationMessage):
            await self._dispatch_fill(inner_header, inner_message)
        elif isinstance(inner_message, BroadcastContMessage):
            # DR-45 (spec Ch 12): same handling as a live 5294 — a replayed
            # start-of-outage clears outstanding orders and arms the flag so a
            # member that reconnects into an outage converges on the same state.
            self._outage_active = inner_message.status == 1
            if self._outage_active:
                self._order_numbers.clear()
                self._requests.clear()
        elif inner_header.transaction_code == 23506:
            return
        else:
            await self._pending.put((inner_header, inner_message))

    async def retransmit(self, sequence: int = 0) -> int:
        """Request a message download and replay missed frames.

        Sends DOWNLOAD_REQUEST (7000) for ``sequence`` (0 = from the start of
        the trading day). The exchange answers with a HEADER_RECORD (7011), one
        MESSAGE_RECORD (7021) per missed message and a TRAILER_RECORD (7031).
        Recovered inner packets are dispatched through the normal pump path.
        Returns the number of recovered messages (excluding framing records).
        """
        if not isinstance(self._transport, _SOCKET_TRANSPORTS):
            raise RuntimeError("retransmission requires a socket transport")
        request = MessageDownloadRequest(
            header=MESSAGE_HEADER(
                transaction_code=7000,
                message_length=48,
                alpha_char="\x01 ",
            ),
            sequence_number=sequence,
        )
        await self._transport.send(encode(request))
        payloads = await self._await_download_payloads()
        for payload in payloads:
            await self._dispatch_recovered(payload)
        return len(payloads)

    async def _await_download_payloads(self) -> list[bytes]:
        """Consume the download stream and return the recovered inner packets.

        Reads queued download records until the TRAILER_RECORD (7031) arrives.
        The wrapped payload of each MESSAGE_RECORD (7021) is collected; unrelated
        frames are put back so a request/response caller can still pick them up.
        """
        payloads: list[bytes] = []
        while True:
            item = await self._pending.get()
            if item is _PUMP_STOP:
                raise ConnectionError("NNF session is closed")
            if not isinstance(item, tuple):
                raise ConnectionError("unexpected queue item")
            _header, message = item
            if isinstance(message, DownloadTrailerMessage):
                return payloads
            if isinstance(message, DownloadDataMessage):
                payloads.append(message.payload)
            else:
                await self._pending.put(item)
                await asyncio.sleep(0)

    async def _dispatch_fill(
        self, header: MESSAGE_HEADER, message: TradeConfirmationMessage
    ) -> None:
        if self._on_execution is None:
            return
        number = int(message.response_order_number)
        # A fill for a just-submitted order may arrive before the awaiting
        # submit call has consumed the queued confirmation and registered the
        # order mapping. Yield briefly to let that happen before resolving.
        client_order_id = None
        for _ in range(20):
            client_order_id = self._client_order_id_for(number)
            if client_order_id is not None:
                break
            await asyncio.sleep(0)
        if client_order_id is None:
            return  # fill for an order we do not track
        self._sequence += 1
        execution = map_trade_confirmation(
            message,
            order_id=client_order_id,
            exchange_order_id=f"NNF-{number:010d}",
            execution_id=f"EXEC-NNF-{self._sequence:06d}",
        )
        await self._on_execution(execution)

    async def _stop_pump(self) -> None:
        if self._pump_task is not None:
            self._pump_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._pump_task
            self._pump_task = None
        while not self._pending.empty():
            self._pending.get_nowait()

    async def _heartbeat_loop(self) -> None:
        """Send periodic heartbeats while the session is active."""
        try:
            while self._session_active:
                await asyncio.sleep(self._heartbeat_interval_seconds or 0.0)
                if not self._session_active:
                    return
                heartbeat = HeartbeatMessage(
                    header=MESSAGE_HEADER(
                        transaction_code=23506, message_length=40
                    )
                )
                await self._transport.send(encode(heartbeat))
        except (ConnectionError, RuntimeError):
            self._session_active = False
        except asyncio.CancelledError:
            pass

    async def _stop_heartbeat(self) -> None:
        if self._heartbeat_task is not None:
            self._heartbeat_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._heartbeat_task
            self._heartbeat_task = None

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

    def _client_order_id_for(self, number: int) -> str | None:
        for client_order_id, order_number in self._order_numbers.items():
            if order_number == number:
                return client_order_id
        return None

    async def _receive_frame(self) -> tuple[MESSAGE_HEADER, object]:
        item = await self._pending.get()
        if item is _PUMP_STOP:
            raise ConnectionError("NNF session is closed")
        if not isinstance(item, tuple):
            raise ConnectionError("unexpected queue item")
        return item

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
