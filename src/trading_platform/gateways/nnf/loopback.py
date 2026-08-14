"""Loopback NNF exchange server and TCP transport.

A real asyncio TCP server on 127.0.0.1 with an ephemeral port that speaks the
NNF interactive protocol against a loopback client. It validates protocol and
transport integration only; it is not a substitute for NSE compatibility.

The server maintains minimal deterministic session and order state:

- SIGN_ON_REQUEST_IN (2300)  -> SIGN_ON_REQUEST_OUT (2301)
- HEARTBEAT (23506)          -> HEARTBEAT echo
- BOARD_LOT_IN (2000)        -> ORDER_CONFIRMATION (2073)
- ORDER_MOD_IN (2040)        -> ORDER_MOD_CONFIRMATION (2074) / REJECT (2042)
- ORDER_CANCEL_IN (2070)     -> ORDER_CANCEL_CONFIRMATION (2075) / REJECT (2072)
- SIGN_OFF_REQUEST_IN (2320) -> SIGN_OFF_REQUEST_OUT (2321)

With ``auto_fill`` enabled the server pushes unsolicited TRADE_CONFIRMATION
(2222) frames after an order confirmation, exactly as Chapter 7 of the spec
describes (fills arrive on the interactive connection). Fills can be split
into multiple partial fills via ``fill_chunks`` or injected manually via
``fill()``.

Modification and cancellation validate the referenced exchange order and its
state rather than blindly confirming based only on the transaction code.
"""

from __future__ import annotations

import asyncio
import contextlib
from dataclasses import dataclass, field

from trading_platform.gateways.nnf.protocol.codec import NNFCodec, decode_header
from trading_platform.gateways.nnf.protocol.messages import (
    MESSAGE_HEADER,
    HeartbeatMessage,
    OrderCancellationConfirmationMessage,
    OrderCancellationRejectMessage,
    OrderConfirmationMessage,
    OrderErrorMessage,
    OrderModificationConfirmationMessage,
    OrderModificationRejectMessage,
    SignOffOutMessage,
    SignOnMessage,
    TradeConfirmationMessage,
)

codec = NNFCodec()

_HEADER_SIZE = 40


async def _read_exact(reader: asyncio.StreamReader, count: int) -> bytes:
    """Read exactly ``count`` bytes, tolerating partial reads."""
    data = b""
    while len(data) < count:
        chunk = await reader.read(count - len(data))
        if not chunk:
            raise ConnectionError("NNF loopback connection closed")
        data += chunk
    return data


async def read_frame(reader: asyncio.StreamReader) -> bytes:
    """Read one length-framed NNF packet using the header message_length."""
    header_bytes = await _read_exact(reader, _HEADER_SIZE)
    header = decode_header(header_bytes)
    body = await _read_exact(reader, header.message_length - _HEADER_SIZE)
    return header_bytes + body


@dataclass
class _OrderState:
    """Deterministic order state tracked by the fake exchange."""

    order_number: int
    token_no: int
    price: int
    volume: int
    remaining: int
    cancelled: bool = False
    client_ref: int = 0
    fill_number: int = 0
    filled_volume: int = 0


@dataclass
class FakeExchangeServer:
    """Minimal deterministic NNF exchange for loopback integration tests."""

    host: str = "127.0.0.1"
    port: int = 0
    reject_order_entries: bool = False
    #: When enabled the exchange pushes unsolicited TRADE_CONFIRMATION (2222)
    #: frames immediately after an order confirmation.
    auto_fill: bool = False
    #: Optional explicit fill sizes for auto-fill (e.g. ``[40, 35]``). When
    #: empty the whole remaining volume fills in one trade.
    fill_chunks: list[int] = field(default_factory=list)
    _server: asyncio.Server | None = field(default=None, repr=False)
    _orders: dict[int, _OrderState] = field(default_factory=dict, repr=False)
    _writers: dict[int, asyncio.StreamWriter] = field(default_factory=dict, repr=False)
    _next_order_number: int = field(default=1, repr=False)
    _connections: int = field(default=0, repr=False)
    _next_fill_number: int = field(default=1, repr=False)

    @property
    def bound_port(self) -> int:
        if self._server is None:
            raise RuntimeError("server not started")
        sock = self._server.sockets[0]
        return int(sock.getsockname()[1])

    async def start(self) -> None:
        self._server = await asyncio.start_server(
            self._handle_client, self.host, self.port
        )

    async def close(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None

    async def __aenter__(self) -> FakeExchangeServer:
        await self.start()
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.close()

    # ------------------------------------------------------------------ wire

    async def _handle_client(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        self._connections += 1
        signed_on = False
        try:
            while True:
                try:
                    packet = await read_frame(reader)
                except (ConnectionError, asyncio.IncompleteReadError, EOFError):
                    break
                header, message = codec.decode(packet)
                response = self._dispatch(header.transaction_code, message, signed_on)
                if response is not None:
                    writer.write(codec.encode(response))
                    await writer.drain()
                    if isinstance(response, OrderConfirmationMessage):
                        self._writers[int(response.order_number)] = writer
                    await self._push_auto_fills(header.transaction_code, response, writer)
                if response is not None and getattr(response, "transaction_code", None) == 2321:
                    break
                if header.transaction_code == 2300:
                    signed_on = True
        finally:
            writer.close()
            with contextlib.suppress(ConnectionError, RuntimeError):
                await writer.wait_closed()

    def _dispatch(
        self, transcode: int, message: object, signed_on: bool
    ) -> object | None:
        if transcode == 2300:
            return self._signon_response(message)
        if transcode == 23506:
            return HeartbeatMessage(
                header=MESSAGE_HEADER(transaction_code=23506, message_length=40)
            )
        if not signed_on:
            return None
        if transcode == 2000:
            return self._order_entry_response(message)
        if transcode == 2040:
            return self._order_modification_response(message)
        if transcode == 2070:
            return self._order_cancellation_response(message)
        if transcode == 2320:
            return SignOffOutMessage(
                header=MESSAGE_HEADER(transaction_code=2321, message_length=190),
                user_id=getattr(message, "header", MESSAGE_HEADER(transaction_code=0)).trader_id,
            )
        return None

    # ------------------------------------------------------------- responses

    def _signon_response(self, message: object) -> SignOnMessage:
        if isinstance(message, SignOnMessage):
            request = message
        else:
            request = SignOnMessage(
                header=MESSAGE_HEADER(transaction_code=2300, message_length=278)
            )
        return SignOnMessage(
            header=MESSAGE_HEADER(
                transaction_code=2301,
                message_length=278,
                trader_id=request.user_id,
            ),
            user_id=request.user_id,
            broker_id=request.broker_id,
            branch_id=request.branch_id,
            version_number=request.version_number,
        )

    def _order_entry_response(self, message: object) -> object:
        if self.reject_order_entries:
            return OrderErrorMessage(
                header=MESSAGE_HEADER(
                    transaction_code=2231,
                    message_length=316,
                    error_code=9,  # generic reject per fake exchange config
                ),
                order_number=getattr(message, "order_number", 0),
                reason_code=1,
            )
        order_number = self._next_order_number
        self._next_order_number += 1
        self._orders[order_number] = _OrderState(
            order_number=order_number,
            token_no=getattr(message, "token_no", 0),
            price=getattr(message, "price", 0),
            volume=getattr(message, "volume", 0),
            remaining=getattr(message, "volume", 0),
            client_ref=order_number,
        )
        return OrderConfirmationMessage(
            header=MESSAGE_HEADER(
                transaction_code=2073,
                message_length=316,
                trader_id=getattr(message, "trader_id", 0),
            ),
            order_number=order_number,
            token_no=getattr(message, "token_no", 0),
            price=getattr(message, "price", 0),
            volume=getattr(message, "volume", 0),
            total_volume_remaining=getattr(message, "volume", 0),
        )

    def _order_modification_response(self, message: object) -> object:
        order_number = getattr(message, "order_number", 0)
        state = self._orders.get(order_number)
        if state is None or state.cancelled:
            return OrderModificationRejectMessage(
                header=MESSAGE_HEADER(
                    transaction_code=2042, message_length=316, error_code=4
                ),
                order_number=order_number,
                reason_code=1,
            )
        new_price = getattr(message, "price", state.price)
        new_volume = getattr(message, "volume", state.volume)
        state.price = new_price
        state.volume = new_volume
        state.remaining = new_volume
        return OrderModificationConfirmationMessage(
            header=MESSAGE_HEADER(
                transaction_code=2074, message_length=316
            ),
            order_number=order_number,
            token_no=state.token_no,
            price=new_price,
            volume=new_volume,
            total_volume_remaining=new_volume,
        )

    def _order_cancellation_response(self, message: object) -> object:
        order_number = getattr(message, "order_number", 0)
        state = self._orders.get(order_number)
        if state is None or state.cancelled:
            return OrderCancellationRejectMessage(
                header=MESSAGE_HEADER(
                    transaction_code=2072, message_length=316, error_code=4
                ),
                order_number=order_number,
                reason_code=1,
            )
        state.cancelled = True
        return OrderCancellationConfirmationMessage(
            header=MESSAGE_HEADER(
                transaction_code=2075, message_length=316
            ),
            order_number=order_number,
            token_no=state.token_no,
            price=state.price,
            volume=state.volume,
            total_volume_remaining=state.remaining,
        )

    # ----------------------------------------------------------- fill push

    async def _push_auto_fills(
        self, transcode: int, response: object, writer: asyncio.StreamWriter
    ) -> None:
        """Push unsolicited trade confirmations after an order confirmation."""
        if not self.auto_fill:
            return
        if not isinstance(response, OrderConfirmationMessage):
            return
        order_number = int(response.order_number)
        state = self._orders.get(order_number)
        if state is None or state.remaining <= 0:
            return
        if self.fill_chunks:
            for chunk in self.fill_chunks:
                await self._push_fill(state, writer, quantity=chunk)
                if state.remaining <= 0:
                    break
        else:
            await self._push_fill(state, writer, quantity=state.remaining)

    async def fill(
        self, order_number: int, *, quantity: int | None = None, price: int | None = None
    ) -> None:
        """Inject a manual fill (unsolicited trade confirmation).

        ``quantity`` defaults to the full remaining volume; ``price`` defaults
        to the current order price. Used by tests to drive partial fills.
        """
        state = self._orders.get(order_number)
        if state is None:
            raise KeyError(f"unknown order number: {order_number}")
        if self._writers.get(order_number) is None:
            raise RuntimeError(f"no writer tracked for order {order_number}")
        await self._push_fill(
            state,
            self._writers[order_number],
            quantity=state.remaining if quantity is None else quantity,
            price=price,
        )

    async def _push_fill(
        self,
        state: _OrderState,
        writer: asyncio.StreamWriter,
        *,
        quantity: int,
        price: int | None = None,
    ) -> None:
        if quantity <= 0 or state.remaining <= 0:
            return
        fill_qty = min(quantity, state.remaining)
        fill_price = state.price if price is None else price
        state.remaining -= fill_qty
        state.filled_volume += fill_qty
        state.fill_number += 1
        message = TradeConfirmationMessage(
            header=MESSAGE_HEADER(
                transaction_code=2222,
                message_length=296,
                trader_id=0,
            ),
            response_order_number=state.order_number,
            broker_id="BR001",
            trader_number=0,
            account_number="",
            buy_sell_indicator=1,
            original_volume=state.volume,
            disclosed_volume=state.volume,
            remaining_volume=state.remaining,
            disclosed_volume_remaining=state.remaining,
            price=state.price,
            good_till_date=0,
            fill_number=self._next_fill_number,
            fill_quantity=fill_qty,
            fill_price=fill_price,
            volume_filled_today=state.filled_volume,
            activity_type="B",
            activity_time=0,
            counter_trader_order_number=state.order_number,
            counter_broker_id="BR001",
            token_no=state.token_no,
            symbol="",
            open_close="O",
            book_type="N",
            last_activity_reference=0,
        )
        self._next_fill_number += 1
        writer.write(codec.encode(message))
        await writer.drain()

    # ------------------------------------------------------------ inspection

    def order_state(self, order_number: int) -> _OrderState | None:
        return self._orders.get(order_number)


@dataclass
class LoopbackTransport:
    """Real TCP loopback client transport with length-based framing."""

    port: int
    host: str = "127.0.0.1"
    _reader: asyncio.StreamReader | None = field(default=None, repr=False)
    _writer: asyncio.StreamWriter | None = field(default=None, repr=False)
    sent: list[bytes] = field(default_factory=list, repr=False)

    async def connect(self) -> None:
        self._reader, self._writer = await asyncio.open_connection(self.host, self.port)

    async def send(self, packet: bytes) -> None:
        if self._writer is None:
            raise RuntimeError("loopback transport not connected")
        self.sent.append(packet)
        self._writer.write(packet)
        await self._writer.drain()

    async def receive(self) -> bytes:
        if self._reader is None:
            raise RuntimeError("loopback transport not connected")
        return await read_frame(self._reader)

    async def close(self) -> None:
        if self._writer is not None:
            self._writer.close()
            with contextlib.suppress(ConnectionError, RuntimeError):
                await self._writer.wait_closed()
            self._writer = None
            self._reader = None

    def clear(self) -> None:
        self.sent.clear()