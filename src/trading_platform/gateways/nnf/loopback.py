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

:class:`FakeBroadcastServer` is the market-data half of the loopback
environment: it streams simulated BCAST_MBO_MBP (7200), BCAST_TICKER (7202)
and BCAST_ONLY_MBP (7208) packets wrapped in BcastPackData envelopes to any
connected broadcast client, so the full NNF quote/trade/depth path can be
exercised over TCP without NSE connectivity.
"""

from __future__ import annotations

import asyncio
import contextlib
import random
import struct
from dataclasses import dataclass, field

from trading_platform.gateways.nnf.protocol.broadcast import (
    pack_broadcast_envelope,
)
from trading_platform.gateways.nnf.protocol.codec import (
    NNFCodec,
    decode_header,
    encode_header,
)
from trading_platform.gateways.nnf.protocol.encryption import (
    AesGcmTransform,
    derive_aes_gcm_transform,
)
from trading_platform.gateways.nnf.protocol.framing import (
    FrameTransform,
    build_direct_frame,
    read_direct_frame,
)
from trading_platform.gateways.nnf.protocol.messages import (
    BCAST_HEADER,
    MESSAGE_HEADER,
    QUICK_ACK_OC_RESP_TR,
    QUICK_ACK_OE_RESP_TR,
    QUICK_ACK_OM_RESP_TR,
    QUICK_ACK_PM_RESP_TR,
    QUICK_ACK_SP_CANCEL_RESP_TR,
    QUICK_ACK_SP_MOD_RESP_TR,
    QUICK_ACK_SP_RESP_TR,
    QUICK_ACK_THRL_RESP_TR,
    QUICK_ACK_TWOL_RESP_TR,
    TRIMMED_BOARD_LOT_ACK_IN_TR,
    TRIMMED_BOARD_LOT_IN_TR,
    TRIMMED_ORDER_CANCEL_ACK_IN_TR,
    TRIMMED_ORDER_CANCEL_IN_TR,
    TRIMMED_ORDER_CONFIRMATION_TR,
    TRIMMED_ORDER_CXL_CONFIRMATION_TR,
    TRIMMED_ORDER_MOD_ACK_IN_TR,
    TRIMMED_ORDER_MOD_CONFIRMATION_TR,
    TRIMMED_ORDER_MOD_IN_TR,
    TRIMMED_ORDER_QUICK_CANCEL_IN_TR,
    TRIMMED_TRADE_CONFIRMATION_TR,
    TRIMMED_TRANSCODES,
    BcastCasRefPriceMessage,
    BcastEnhncdMarketWatchMessage,
    BcastIndexMapDetails,
    BcastIndexMapTableMessage,
    BcastIndexMasterChangeMessage,
    BcastIndicesMessage,
    BcastIndustryIndicesMessage,
    BcastLimitPriceProtectionRangeMessage,
    BcastMarketWatchMessage,
    BcastMboMbpMessage,
    BcastOnlyMbpMessage,
    BcastTickerMessage,
    BoxSignOffMessage,
    BoxSignOnRequestMessage,
    BoxSignOnResponseMessage,
    BranchOrderValueLimitUpdateMessage,
    BroadcastContMessage,
    BroadcastSystemInfoMessage,
    BroadcastVctMessage,
    ColUserStatusChangeRequest,
    ColUserStatusChangeResponse,
    ContractDescription,
    DownloadDataMessage,
    DownloadHeaderMessage,
    DownloadTrailerMessage,
    EnhncdMarketWatchRecord,
    EnhncdMktWiseInfo,
    ExchangePortfolioResponseMessage,
    GiveUpApproveConfirmationMessage,
    GrRequestMessage,
    GrResponseMessage,
    HeartbeatMessage,
    IndexDetailsDownload,
    IndustryIndexData,
    IndustryIndexReportMessage,
    IndustryIndices,
    LimitPriceProtectionRangeDetails,
    MarketStatus,
    MarketWatchRecord,
    MboInfo,
    MbpInfo,
    MbpInformation,
    MktIndexReportMessage,
    MktStatsData,
    MktWiseInfo,
    MsIndices,
    NormalOrderLimitUpdateMessage,
    OnlyMbpData,
    OrderCancellationConfirmationMessage,
    OrderCancellationRejectMessage,
    OrderConfirmationMessage,
    OrderEntryMessage,
    OrderErrorMessage,
    OrderModificationConfirmationMessage,
    OrderModificationRejectMessage,
    PortfolioData,
    PriceModificationMessage,
    QuickAckResponseMessage,
    ReportHeaderMessage,
    ReportMarketStatsMessage,
    ReportTrailerMessage,
    ResetUserPasswordMessage,
    SecInfo,
    SectorIndexData,
    SectorIndexReportMessage,
    SecureBoxRegistrationResponseMessage,
    SecurityMasterUpdateMessage,
    SecurityOpenMessage,
    SignOffOutMessage,
    SignOnMessage,
    SpdMbpLevel,
    SpdOrderEntryMessage,
    SpreadCombinationMasterUpdateMessage,
    SpreadMbpMessage,
    SystemInfoDataMessage,
    TickerIndexInfo,
    TokenAndRefPrice,
    TradeCancellationOutMessage,
    TradeConfirmationMessage,
    TradeErrorResponseMessage,
    TradeInquiryMessage,
    TradeModificationConfirmationMessage,
    TrimmedModCxlMessage,
    TrimmedOrderEntryMessage,
    TrimmedOrderResponseMessage,
    TrimmedTradeConfirmationMessage,
    UpdateLdbHeaderMessage,
    UserAddrUnlockConfirmMessage,
    UserAddrUnlockRequest,
    UserOrderValueLimitUpdateMessage,
    UserTrdModCxlStatusChangeRequest,
    UserTrdModCxlStatusChangeResponse,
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


async def read_any_frame(reader: asyncio.StreamReader) -> tuple[bytes, bool]:
    """Read one interactive frame, returning ``(packet, is_trimmed)``.

    Trimmed (pack(2)) packets begin with a two-byte transaction code and carry
    no MESSAGE_HEADER, so their length comes from the codec's fixed layouts
    rather than ``message_length``. The caller dispatches via
    :meth:`NNFCodec.decode_trimmed` when ``is_trimmed`` is true.
    """
    prefix = await _read_exact(reader, 2)
    if len(prefix) < 2:
        raise ConnectionError("NNF loopback connection closed")
    transcode = struct.unpack(">h", prefix)[0]
    if transcode in TRIMMED_TRANSCODES:
        model = TRIMMED_TRANSCODES[transcode]
        rest = await _read_exact(reader, model.packet_length - 2)
        return prefix + rest, True
    header_bytes = prefix + await _read_exact(reader, _HEADER_SIZE - 2)
    header = decode_header(header_bytes)
    body = await _read_exact(reader, header.message_length - _HEADER_SIZE)
    return header_bytes + body, False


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
    trader_id: int = 0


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
    #: When enabled every frame on the wire is wrapped in the 22-byte
    #: direct-interface transport header (Length + Sequence + MD5) and the
    #: server keeps a message history so DOWNLOAD_REQUEST (7000) can replay
    #: missed frames (spec Chapter 11 / Chapter 3).
    direct_framing: bool = False
    #: Number of outbound frames to silently drop (simulates a lost packet on
    #: the wire). Dropped frames are still recorded in the message history so
    #: a DOWNLOAD_REQUEST can recover them; only the socket write is skipped.
    drop_frames: int = 0
    #: Optional AES-GCM transform (spec Chapter 10) applied to direct-interface
    #: frames. When set, every frame on the wire is encrypted and the transport
    #: header carries the authentication tag instead of the MD5 checksum.
    direct_transform: FrameTransform | None = None
    #: New-encryption mode (spec Ch 11): the exchange issues AES-256-GCM
    #: material in the GR response and arms its transform only after the
    #: unencrypted SECURE_BOX_REGISTRATION_REQUEST (the "first message after
    #: connecting through TCP"); every later frame is encrypted/authenticated.
    #: The transform is derived from the same material returned in GR, so a
    #: live client building its transform from the GR response stays in sync.
    new_encryption: bool = False
    #: When enabled the exchange pushes the interactive-style Chapter 9 master
    #: data packets (SECURITY_OPEN_PRICE 6013, BCAST_INDEX_MSTR_CHG 7325 and
    #: BCAST_INDEX_MAP_TABLE 7326) immediately after a successful sign-on.
    push_master_data_on_sign_on: bool = False
    #: DR-45 outage simulation: while true the exchange broadcasts a start-of-
    #: outage (5294, status=1) to every connected client and replays it on each
    #: new sign-on (spec Chapter 12 / DR-45 step 3), so a reconnecting member
    #: receives it as part of the reconnect sequence.
    outage_active: bool = False
    _server: asyncio.Server | None = field(default=None, repr=False)
    _orders: dict[int, _OrderState] = field(default_factory=dict, repr=False)
    _writers: dict[int, asyncio.StreamWriter] = field(default_factory=dict, repr=False)
    _connected_writers: list[asyncio.StreamWriter] = field(
        default_factory=list, repr=False
    )
    #: Per-connection active AES-GCM transform. In new-encryption mode the
    #: exchange arms each connection's transform individually after its
    #: unencrypted secure-box registration, so reconnects do not leak a stale
    #: armed transform across connections.
    _writer_transforms: dict[asyncio.StreamWriter, FrameTransform] = field(
        default_factory=dict, repr=False
    )
    _next_order_number: int = field(default=1, repr=False)
    _connections: int = field(default=0, repr=False)
    _next_fill_number: int = field(default=1, repr=False)
    #: Outbound sequence number for direct-interface framing.
    _next_direct_sequence: int = field(default=1, repr=False)
    #: (sequence, message_data) history for DOWNLOAD_REQUEST replay.
    _message_history: list[tuple[int, bytes]] = field(
        default_factory=list, repr=False
    )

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
        self._connected_writers.append(writer)
        signed_on = False
        # Per-connection active transform: starts at the configured static
        # ``direct_transform`` (encrypted-from-frame-1 tests) and, in
        # new-encryption mode, is armed after the unencrypted secure-box
        # registration. Tracking it per connection keeps a reconnect from
        # reusing a stale armed transform.
        active_transform = self.direct_transform
        try:
            while True:
                try:
                    if self.direct_framing:
                        packet = await self._read_direct_packet(
                            reader, transform=active_transform
                        )
                    else:
                        packet, _is_trimmed = await read_any_frame(reader)
                except (
                    ConnectionError,
                    asyncio.IncompleteReadError,
                    EOFError,
                ):
                    break
                transcode, message = self._decode_packet(packet)
                if transcode == 7000:
                    responses = self._download_response(message)
                    for response in responses:
                        await self._write_packet(
                            writer,
                            codec.encode(response),
                            sequence=0,
                            record_history=False,
                            transform=active_transform,
                        )
                    continue
                response = self._dispatch(transcode, message, signed_on)
                if (
                    self.new_encryption
                    and transcode == 23008
                    and active_transform is None
                ):
                    # New-encryption arming: the secure-box registration is
                    # the only unencrypted message; arm this connection's
                    # transform from the material already issued in GR so every
                    # later frame (its response included) is encrypted.
                    active_transform = self._new_encryption_transform()
                    self._writer_transforms[writer] = active_transform
                if response is not None:
                    await self._write_packet(
                        writer,
                        codec.encode(response),
                        transform=active_transform,
                    )
                    if isinstance(
                        response, (OrderConfirmationMessage, TrimmedOrderResponseMessage)
                    ):
                        order_number = int(response.order_number)
                        self._writers[order_number] = writer
                    await self._push_auto_fills(transcode, response, writer)
                if response is not None and getattr(response, "transaction_code", None) == 2321:
                    break
                if transcode == 2300:
                    signed_on = True
                    if self.push_master_data_on_sign_on:
                        for master in self._push_signed_on_master_data():
                            await self._write_packet(
                                writer, master, transform=active_transform
                            )
                    if self.outage_active:
                        # DR-45 step 3: a member reconnecting while the primary
                        # site is down receives the start-of-outage (5294)
                        # immediately after sign-on so it can clear orders.
                        await self._write_packet(
                            writer,
                            self._outage_packet(0, status=1),
                            transform=active_transform,
                        )
        finally:
            with contextlib.suppress(ValueError):
                self._connected_writers.remove(writer)
            self._writer_transforms.pop(writer, None)
            writer.close()
            with contextlib.suppress(ConnectionError, RuntimeError):
                await writer.wait_closed()

    async def _read_direct_packet(
        self, reader: asyncio.StreamReader, *, transform: FrameTransform | None
    ) -> bytes:
        """Read one direct-interface frame and return its message data."""
        _sequence, message_data = await read_direct_frame(
            reader, transform=transform
        )
        return message_data

    def _decode_packet(self, packet: bytes) -> tuple[int, object]:
        """Decode a packet, dispatching trimmed vs header-framed content."""
        if len(packet) >= 2 and struct.unpack(">h", packet[:2])[0] in TRIMMED_TRANSCODES:
            transcode, message = codec.decode_trimmed(packet)
            return transcode, message
        header, decoded = codec.decode(packet)
        return header.transaction_code, decoded

    async def _write_packet(
        self,
        writer: asyncio.StreamWriter,
        packet: bytes,
        *,
        sequence: int | None = None,
        record_history: bool = True,
        transform: FrameTransform | None = None,
    ) -> None:
        """Send a response, wrapping it in the direct-interface header if needed.

        ``sequence`` overrides the automatic incrementing outbound sequence
        (used by download stream records, which are replays and must not advance
        the counter that drives client gap detection). ``record_history``
        controls whether the frame is added to the retransmission history.
        ``transform`` is the per-connection active transform (armed after the
        secure-box registration in new-encryption mode); when omitted it falls
        back to the connection's recorded transform or the static
        ``direct_transform``.
        """
        if transform is None:
            transform = self._writer_transforms.get(
                writer, self.direct_transform
            )
        if self.direct_framing:
            seq = sequence if sequence is not None else self._next_direct_sequence
            if sequence is None:
                self._next_direct_sequence += 1
            if record_history:
                self._message_history.append((seq, packet))
            if self.drop_frames > 0 and record_history:
                self.drop_frames -= 1
                await writer.drain()
                return
            writer.write(build_direct_frame(packet, seq, transform=transform))
        else:
            if self.drop_frames > 0 and record_history:
                self.drop_frames -= 1
                await writer.drain()
                return
            writer.write(packet)
        await writer.drain()

    def _download_response(
        self, message: object
    ) -> list[object]:
        """Build the MESSAGE_RECORD stream for a DOWNLOAD_REQUEST (7000).

        Returns a HEADER_RECORD (7011), one MESSAGE_RECORD (7021) per message
        in history whose sequence is greater than the requested sequence
        number, and a TRAILER_RECORD (7031). When the requested sequence is
        zero the whole history is replayed.
        """
        requested = getattr(message, "sequence_number", 0)
        requested = max(0, int(requested))
        records: list[object] = [
            DownloadHeaderMessage(
                header=MESSAGE_HEADER(transaction_code=7011, message_length=40)
            )
        ]
        for sequence, packet in self._message_history:
            if sequence <= requested:
                continue
            records.append(
                DownloadDataMessage(
                    header=MESSAGE_HEADER(
                        transaction_code=7021, message_length=40 + len(packet)
                    ),
                    payload=packet,
                )
            )
        records.append(
            DownloadTrailerMessage(
                header=MESSAGE_HEADER(transaction_code=7031, message_length=40)
            )
        )
        return records

    def _dispatch(
        self, transcode: int, message: object, signed_on: bool
    ) -> object | None:
        if transcode == 2300:
            return self._signon_response(message)
        if transcode == 23506:
            return HeartbeatMessage(
                header=MESSAGE_HEADER(transaction_code=23506, message_length=40)
            )
        if transcode == 2400:
            return self._gr_response(message)
        if transcode == 23008:
            return self._secure_box_registration_response(message)
        if transcode == 23000:
            return self._box_sign_on_response(message)
        if transcode == 20322:
            return self._box_sign_off_response(message)
        if transcode == 1600:
            return self._system_info_response()
        if transcode == 1775:
            return self._exchange_portfolio_response()
        if transcode == 7300:
            return self._update_local_database_response()
        if transcode == 9002:
            return self._batch_cancel_response(message)
        if transcode == 2062:
            return self._kill_switch_response(message)
        if not signed_on:
            return None
        if transcode == 2000:
            return self._order_entry_response(message)
        if transcode in (2100, 2102, 2104):
            return self._spread_order_entry_response(message)
        if transcode == 2106:
            return self._spread_order_cancellation_response(message)
        if transcode == 2118:
            return self._spread_order_modification_response(message)
        if transcode == 2040:
            return self._order_modification_response(message)
        if transcode == 2070:
            return self._order_cancellation_response(message)
        if transcode == 2320:
            return SignOffOutMessage(
                header=MESSAGE_HEADER(
                    transaction_code=2321, message_length=190
                ),
                user_id=getattr(
                    message, "header", MESSAGE_HEADER(transaction_code=0)
                ).trader_id,
            )
        if transcode == TRIMMED_BOARD_LOT_IN_TR:
            return self._trimmed_order_entry_response(message)
        if transcode in (TRIMMED_ORDER_MOD_IN_TR, TRIMMED_ORDER_QUICK_CANCEL_IN_TR):
            return self._trimmed_order_modification_response(message)
        if transcode == TRIMMED_ORDER_CANCEL_IN_TR:
            return self._trimmed_order_cancellation_response(message)
        # Chapter 15 immediate-ack requests: respond with the quick ack before
        # the final confirmation. Requests 20400/20402/20404 share the trimmed
        # layouts; 20406 is PRICE_MOD; 20408-20416 are MS_SPD_OE_REQUEST.
        if transcode == TRIMMED_BOARD_LOT_ACK_IN_TR:
            return self._quick_ack_response(QUICK_ACK_OE_RESP_TR, message)
        if transcode == TRIMMED_ORDER_MOD_ACK_IN_TR:
            return self._quick_ack_response(QUICK_ACK_OM_RESP_TR, message)
        if transcode == TRIMMED_ORDER_CANCEL_ACK_IN_TR:
            return self._quick_ack_response(QUICK_ACK_OC_RESP_TR, message)
        if transcode == 20406:
            return self._quick_ack_response(QUICK_ACK_PM_RESP_TR, message)
        if transcode in (20408, 20410, 20412, 20414, 20416):
            response_code = {
                20408: QUICK_ACK_SP_RESP_TR,
                20410: QUICK_ACK_TWOL_RESP_TR,
                20412: QUICK_ACK_THRL_RESP_TR,
                20414: QUICK_ACK_SP_CANCEL_RESP_TR,
                20416: QUICK_ACK_SP_MOD_RESP_TR,
            }[transcode]
            return self._quick_ack_response(response_code, message)
        if transcode == 5445:
            return self._trade_modification_response(message)
        if transcode == 5440:
            return self._trade_cancellation_response(message)
        if transcode == 5716:
            return self._branch_order_value_limit_update_response(message)
        if transcode == 5730:
            return self._user_order_value_limit_update_response(message)
        if transcode == 5732:
            return self._normal_order_limit_update_response(message, 5733)
        if transcode == 5771:
            return self._normal_order_limit_update_response(message, 5772)
        if transcode == 5740:
            return self._reset_user_password_response(message)
        if transcode == 5744:
            return self._col_user_status_change_response(message)
        if transcode == 5738:
            return self._user_trd_mod_status_change_response(message)
        if transcode == 5427:
            return self._user_addr_unlock_response(message)
        if transcode == 5584:
            return self._reset_user_id_response(message)
        return None

    def _push_signed_on_master_data(self) -> list[bytes]:
        """Return the Chapter 9 MESSAGE_HEADER master-data packets pushed on
        sign-on.

        SECURITY_OPEN_PRICE (6013), BCAST_INDEX_MSTR_CHG (7325) and
        BCAST_INDEX_MAP_TABLE (7326) are interactive-style broadcasts framed
        with a MESSAGE_HEADER rather than a BCAST_HEADER, so they travel on
        the sign-on session instead of the BcastPackData envelope stream.
        """
        packets: list[bytes] = [
            codec.encode(
                SecurityOpenMessage(
                    header=MESSAGE_HEADER(
                        transaction_code=6013, message_length=62
                    ),
                    symbol="NIFTY",
                    series="FX",
                    token=2885,
                    opening_price=12000,
                )
            ),
            codec.encode(
                BcastIndexMasterChangeMessage(
                    header=MESSAGE_HEADER(
                        transaction_code=7325, message_length=450
                    ),
                    no_of_records=17,
                    records=[
                        IndexDetailsDownload(
                            index_name=f"NIFTY {i:02d}",
                            token=100 + i,
                            last_update_date_time=20260101,
                        )
                        for i in range(17)
                    ],
                )
            ),
            codec.encode(
                BcastIndexMapTableMessage(
                    header=MESSAGE_HEADER(
                        transaction_code=7326, message_length=452
                    ),
                    no_of_records=10,
                    records=[
                        BcastIndexMapDetails(
                            bcast_name=f"INDEX {i:02d}",
                            changed_name=f"IDX {i:02d}",
                            delete_flag="N",
                            last_update_date_time=20260101,
                        )
                        for i in range(10)
                    ],
                )
            ),
        ]
        return packets

    # ------------------------------------------------------------- responses

    def _quick_ack_response(
        self, transcode: int, message: object
    ) -> QuickAckResponseMessage:
        """Immediate-ack response (MS_ACK_RESPONSE, spec Ch 15).

        Echoes the trader id from the request and the reference value when the
        request carries one; the exchange sends this before the final
        confirmation/rejection.
        """
        trader_id = 0
        reference = 0
        if isinstance(message, TrimmedOrderEntryMessage):
            trader_id = message.trader_id
            reference = int(message.nnf_field) & 0xFFFFFFFF
        elif isinstance(message, TrimmedModCxlMessage):
            trader_id = message.trader_id
            reference = int(message.last_activity_reference) & 0xFFFFFFFF
        elif isinstance(message, PriceModificationMessage):
            trader_id = getattr(message, "trader_id", 0)
            reference = self._reference_to_int(getattr(message, "reference", None))
        elif isinstance(message, SpdOrderEntryMessage):
            trader_id = message.trader_id
            reference = message.order_number & 0xFFFFFFFF
        return QuickAckResponseMessage(
            transaction_code=transcode,
            trader_id=trader_id,
            timestamp=0,
            reference=reference,
            error_code=0,
            message_length=22,
        )

    @staticmethod
    def _reference_to_int(reference: object) -> int:
        """Best-effort conversion of a request reference field to an int."""
        if isinstance(reference, int):
            return reference
        if isinstance(reference, str):
            try:
                return int(reference.strip() or "0") & 0xFFFFFFFF
            except ValueError:
                return 0
        return 0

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

    def _gr_response(self, message: object) -> GrResponseMessage:
        """Answer GR_REQUEST (2400) with the allocated gateway connection.

        Mirrors spec Chapter 11: the exchange returns the gateway server
        address, session key and cryptographic material on the SSL control
        connection. The loopback exchange reuses its own bound port so the
        client can reconnect and complete the box login sequence.

        In new-encryption mode the response carries the 136-byte AES-256-GCM
        layout (static/dynamic IV + additional key); the client derives its
        transform from these fields and the exchange arms the same transform
        after the unencrypted secure-box registration.
        """
        request = (
            message
            if isinstance(message, GrRequestMessage)
            else GrRequestMessage(header=MESSAGE_HEADER(transaction_code=2400, message_length=48))
        )
        if self.new_encryption:
            return GrResponseMessage(
                header=MESSAGE_HEADER(
                    transaction_code=2401,
                    message_length=136,
                    error_code=0,
                ),
                box_id=request.box_id,
                broker_id=request.broker_id,
                ip_address=self.host,
                port=self.bound_port,
                session_key="SESSKEY1",
                cryptographic_key="0123456789ABCDEF0123456789ABCDEF",
                static_cryptographic_iv="STATIC12",
                dynamic_cryptographic_iv=100,
                cryptographic_additional_key="AADDATA12XYZ",
            )
        return GrResponseMessage(
            header=MESSAGE_HEADER(
                transaction_code=2401,
                message_length=124,
                error_code=0,
            ),
            box_id=request.box_id,
            broker_id=request.broker_id,
            ip_address=self.host,
            port=self.bound_port,
            session_key="SESSKEY1",
            cryptographic_key="0123456789ABCDEF0123456789ABCDEF",
            cryptographic_iv="0123456789ABCDEF",
        )

    def _new_encryption_transform(self) -> AesGcmTransform:
        """Build the exchange-side AES-GCM transform from the GR material.

        The material must match what :meth:`_gr_response` issues, so a live
        client deriving its transform from the GR response (via
        :func:`derive_aes_gcm_transform`) stays in sync with the exchange.
        """
        return derive_aes_gcm_transform(
            GrResponseMessage(
                header=MESSAGE_HEADER(
                    transaction_code=2401,
                    message_length=136,
                    error_code=0,
                ),
                box_id=0,
                broker_id="",
                ip_address="",
                port=0,
                session_key="SESSKEY1",
                cryptographic_key="0123456789ABCDEF0123456789ABCDEF",
                static_cryptographic_iv="STATIC12",
                dynamic_cryptographic_iv=100,
                cryptographic_additional_key="AADDATA12XYZ",
            )
        )

    def _secure_box_registration_response(
        self, message: object
    ) -> SecureBoxRegistrationResponseMessage:
        """Acknowledge SECURE_BOX_REGISTRATION_REQUEST (23008)."""
        return SecureBoxRegistrationResponseMessage(
            header=MESSAGE_HEADER(
                transaction_code=23009,
                message_length=40,
                error_code=0,
            )
        )

    def _box_sign_on_response(self, message: object) -> BoxSignOnResponseMessage:
        """Authenticate a box sign-on (23000) against the session key."""
        request = (
            message
            if isinstance(message, BoxSignOnRequestMessage)
            else BoxSignOnRequestMessage(
                header=MESSAGE_HEADER(transaction_code=23000, message_length=60)
            )
        )
        if request.session_key and request.session_key != "SESSKEY1":
            return BoxSignOnResponseMessage(
                header=MESSAGE_HEADER(
                    transaction_code=23001,
                    message_length=52,
                    error_code=9,  # invalid session key
                ),
                box_id=request.box_id,
            )
        return BoxSignOnResponseMessage(
            header=MESSAGE_HEADER(
                transaction_code=23001,
                message_length=52,
                error_code=0,
            ),
            box_id=request.box_id,
        )

    def _box_sign_off_response(self, message: object) -> BoxSignOffMessage:
        """Echo the box sign-off (20322) when the exchange terminates."""
        request = (
            message
            if isinstance(message, BoxSignOffMessage)
            else BoxSignOffMessage(header=MESSAGE_HEADER(transaction_code=20322, message_length=42))
        )
        return BoxSignOffMessage(
            header=MESSAGE_HEADER(
                transaction_code=20322,
                message_length=42,
                error_code=0,
            ),
            box_id=request.box_id,
        )

    def _system_info_response(self) -> SystemInfoDataMessage:
        """Answer SYSTEM_INFORMATION_IN (1600) with market status + parameters."""
        return SystemInfoDataMessage(
            header=MESSAGE_HEADER(
                transaction_code=1601,
                message_length=106,
                error_code=0,
            ),
            market_status=MarketStatus(normal=1, oddlot=1, spot=1, auction=1),
            ex_market_status=MarketStatus(normal=1, oddlot=1, spot=1, auction=1),
            pl_market_status=MarketStatus(normal=1, oddlot=1, spot=1, auction=1),
            update_portfolio="Y",
            market_index=0,
            default_settlement_normal=1,
            default_settlement_spot=1,
            default_settlement_auction=1,
            competitor_period=0,
            solicitor_period=0,
            warning_percent=10,
            volume_freeze_percent=20,
            snap_quote_time=30,
            board_lot_quantity=75,
            tick_size=5,
            maximum_gtc_days=5,
            disclosed_quantity_percent_allowed=20,
            risk_free_interest_rate=4,
        )

    def _exchange_portfolio_response(self) -> ExchangePortfolioResponseMessage:
        """Answer EXCH_PORTF_IN (1775) with a single default portfolio."""
        return ExchangePortfolioResponseMessage(
            header=MESSAGE_HEADER(
                transaction_code=1776,
                message_length=329,
                error_code=0,
            ),
            number_of_records=1,
            more_records="N",
            filler="",
            records=[
                PortfolioData(
                    portfolio="DEFAULT",
                    token=1,
                    last_update_dt_time=0,
                    delete_flag="N",
                )
            ],
        )

    def _update_local_database_response(self) -> UpdateLdbHeaderMessage:
        """Answer UPDATE_LOCALDB_IN (7300) by starting a download stream.

        The loopback exchange acknowledges the request with an empty
        UPDATE_LOCALDB_HEADER (7307) so clients can drive the download flow.
        """
        return UpdateLdbHeaderMessage(
            header=MESSAGE_HEADER(
                transaction_code=7307,
                message_length=42,
                error_code=0,
            ),
            reserved="",
        )

    def _batch_cancel_response(self, message: object) -> object | None:
        """Cancel every tracked order for the requested user/contract.

        BATCH_ORDER_CANCEL (9002) uses the MS_OE_REQUEST layout: token_no -1
        cancels all orders, a specific token cancels only that contract, and
        trader_id scopes the user (spec Chapter 4). Cancelling nothing still
        succeeds per the spec; the confirmation only carries order data when
        a matching order exists.
        """
        request = (
            message
            if isinstance(message, OrderEntryMessage)
            else OrderEntryMessage(header=MESSAGE_HEADER(transaction_code=9002))
        )
        token_no = getattr(request, "token_no", -1)
        trader_id = getattr(request, "trader_id", 0)
        for state in list(self._orders.values()):
            if state.cancelled:
                continue
            if token_no != -1 and state.token_no != token_no:
                continue
            if trader_id and getattr(state, "trader_id", 0) and state.trader_id != trader_id:
                continue
            state.cancelled = True
        # A single confirmation reporting the (empty) batch result.
        return OrderCancellationConfirmationMessage(
            header=MESSAGE_HEADER(
                transaction_code=2075,
                message_length=316,
                error_code=0,
            ),
            order_number=0,
            token_no=token_no,
            price=0,
            volume=0,
            total_volume_remaining=0,
        )

    def _kill_switch_response(self, message: object) -> object | None:
        """Cancel all orders for a kill switch (2062), echoing the request.

        Kill switch uses the MS_OE_REQUEST layout: trader_id 0 is a member
        level kill switch and token -1 cancels every contract. The loopback
        cancels all matching outstanding orders and returns an order-error
        (2231) with a zero error code as the kill-switch error response, per
        spec Chapter 4/13.
        """
        request = (
            message
            if isinstance(message, OrderEntryMessage)
            else OrderEntryMessage(header=MESSAGE_HEADER(transaction_code=2062))
        )
        token_no = getattr(request, "token_no", -1)
        trader_id = getattr(request, "trader_id", 0)
        for state in list(self._orders.values()):
            if state.cancelled:
                continue
            if token_no != -1 and state.token_no != token_no:
                continue
            if trader_id and getattr(state, "trader_id", 0) and state.trader_id != trader_id:
                continue
            state.cancelled = True
        return OrderErrorMessage(
            header=MESSAGE_HEADER(
                transaction_code=2231,
                message_length=316,
                error_code=0,
            ),
            order_number=0,
            reason_code=0,
        )

    def _branch_order_value_limit_update_response(
        self, message: object
    ) -> BranchOrderValueLimitUpdateMessage:
        """Echo a branch order value limit update (5716 -> 5717)."""
        request = (
            message
            if isinstance(message, BranchOrderValueLimitUpdateMessage)
            else BranchOrderValueLimitUpdateMessage(
                header=MESSAGE_HEADER(transaction_code=5716, message_length=136)
            )
        )
        return BranchOrderValueLimitUpdateMessage(
            header=MESSAGE_HEADER(
                transaction_code=5717,
                message_length=136,
                error_code=0,
            ),
            broker_id=request.broker_id,
            branch_id=request.branch_id,
            branch_limits=list(request.branch_limits),
        )

    def _user_order_value_limit_update_response(
        self, message: object
    ) -> UserOrderValueLimitUpdateMessage:
        """Echo a user order value limit update (5730 -> 5731)."""
        request = (
            message
            if isinstance(message, UserOrderValueLimitUpdateMessage)
            else UserOrderValueLimitUpdateMessage(
                header=MESSAGE_HEADER(transaction_code=5730, message_length=208)
            )
        )
        return UserOrderValueLimitUpdateMessage(
            header=MESSAGE_HEADER(
                transaction_code=5731,
                message_length=208,
                error_code=0,
            ),
            broker_id=request.broker_id,
            branch_id=request.branch_id,
            user_id=request.user_id,
            user_limits=list(request.user_limits),
        )

    def _normal_order_limit_update_response(
        self, message: object, response_code: int
    ) -> NormalOrderLimitUpdateMessage:
        """Echo a normal/spread order limit update (5732 -> 5733, 5771 -> 5772)."""
        request = (
            message
            if isinstance(message, NormalOrderLimitUpdateMessage)
            else NormalOrderLimitUpdateMessage(
                header=MESSAGE_HEADER(transaction_code=5732, message_length=66)
            )
        )
        return NormalOrderLimitUpdateMessage(
            header=MESSAGE_HEADER(
                transaction_code=response_code,
                message_length=66,
                error_code=0,
            ),
            broker_id=request.broker_id,
            user_id=request.user_id,
            order_qty_limit=request.order_qty_limit,
            order_val_limit=request.order_val_limit,
        )

    def _reset_user_password_response(
        self, message: object
    ) -> ResetUserPasswordMessage:
        """Echo a reset user password request (5740 -> 5741)."""
        request = (
            message
            if isinstance(message, ResetUserPasswordMessage)
            else ResetUserPasswordMessage(
                header=MESSAGE_HEADER(transaction_code=5740, message_length=58)
            )
        )
        return ResetUserPasswordMessage(
            header=MESSAGE_HEADER(
                transaction_code=5741,
                message_length=58,
                error_code=0,
            ),
            user_id=request.user_id,
        )

    def _reset_user_id_response(self, message: object) -> SignOnMessage:
        """Echo a reset user id request (5584 -> 5585, MS_SIGNON layout)."""
        request = (
            message
            if isinstance(message, SignOnMessage)
            else SignOnMessage(header=MESSAGE_HEADER(transaction_code=5584))
        )
        return SignOnMessage(
            header=MESSAGE_HEADER(
                transaction_code=5585,
                message_length=278,
                error_code=0,
            ),
            user_id=request.user_id,
        )

    def _col_user_status_change_response(
        self, message: object
    ) -> ColUserStatusChangeResponse:
        """Echo a COL status change request (5744 -> 5745)."""
        request = (
            message
            if isinstance(message, ColUserStatusChangeRequest)
            else ColUserStatusChangeRequest(
                header=MESSAGE_HEADER(transaction_code=5744, message_length=52)
            )
        )
        return ColUserStatusChangeResponse(
            header=MESSAGE_HEADER(
                transaction_code=5745,
                message_length=46,
                error_code=0,
            ),
            user_id=request.user_id,
            col_user_bit=request.col_user_bit,
        )

    def _user_trd_mod_status_change_response(
        self, message: object
    ) -> UserTrdModCxlStatusChangeResponse:
        """Echo a trade-mod/cxl status change request (5738 -> 5739)."""
        request = (
            message
            if isinstance(message, UserTrdModCxlStatusChangeRequest)
            else UserTrdModCxlStatusChangeRequest(
                header=MESSAGE_HEADER(transaction_code=5738, message_length=52)
            )
        )
        return UserTrdModCxlStatusChangeResponse(
            header=MESSAGE_HEADER(
                transaction_code=5739,
                message_length=46,
                error_code=0,
            ),
            user_id=request.user_id,
            trd_mod_cxl_bit=request.trd_mod_cxl_bit,
        )

    def _user_addr_unlock_response(
        self, message: object
    ) -> UserAddrUnlockConfirmMessage:
        """Echo a user unlock request (5427 -> 5428 confirm)."""
        request = (
            message
            if isinstance(message, UserAddrUnlockRequest)
            else UserAddrUnlockRequest(
                header=MESSAGE_HEADER(transaction_code=5427, message_length=114)
            )
        )
        return UserAddrUnlockConfirmMessage(
            header=MESSAGE_HEADER(
                transaction_code=5428,
                message_length=80,
                error_code=0,
            ),
            user_id=request.user_id,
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
            trader_id=getattr(message, "trader_id", 0),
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

    def _spread_order_entry_response(self, message: object) -> object:
        """Accept a spread order entry (2100/2102/2104) with a spread confirmation."""
        if self.reject_order_entries:
            return OrderErrorMessage(
                header=MESSAGE_HEADER(
                    transaction_code=2231,
                    message_length=316,
                    error_code=9,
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
            trader_id=getattr(message, "trader_id", 0),
        )
        request = (
            message
            if isinstance(message, SpdOrderEntryMessage)
            else SpdOrderEntryMessage(header=MESSAGE_HEADER(transaction_code=2100))
        )
        confirmation_code = {
            2100: 2124,
            2102: 2125,
            2104: 2126,
        }.get(
            getattr(message, "header", MESSAGE_HEADER(transaction_code=2100))
            .transaction_code,
            2124,
        )
        return SpdOrderEntryMessage(
            header=MESSAGE_HEADER(
                transaction_code=confirmation_code,
                message_length=480,
                trader_id=getattr(message, "trader_id", 0),
            ),
            order_number=order_number,
            token_no=getattr(message, "token_no", 0),
            price=getattr(message, "price", 0),
            volume=getattr(message, "volume", 0),
            total_volume_remaining=getattr(message, "volume", 0),
            price_diff=getattr(request, "price_diff", 0),
            leg2=request.leg2,
            leg3=request.leg3,
        )

    def _spread_order_cancellation_response(self, message: object) -> object:
        """Cancel a spread order (2106) with a spread cancellation confirmation."""
        order_number = getattr(message, "order_number", 0)
        state = self._orders.get(order_number)
        if state is None or state.cancelled:
            return OrderErrorMessage(
                header=MESSAGE_HEADER(
                    transaction_code=2231, message_length=316, error_code=4
                ),
                order_number=order_number,
                reason_code=1,
            )
        state.cancelled = True
        return SpdOrderEntryMessage(
            header=MESSAGE_HEADER(
                transaction_code=2130,
                message_length=480,
                trader_id=getattr(message, "trader_id", 0),
            ),
            order_number=order_number,
            token_no=getattr(message, "token_no", 0),
            volume=getattr(message, "volume", 0),
        )

    def _spread_order_modification_response(self, message: object) -> object:
        """Modify a spread order (2118) with a spread modification confirmation."""
        order_number = getattr(message, "order_number", 0)
        state = self._orders.get(order_number)
        if state is None or state.cancelled:
            return OrderErrorMessage(
                header=MESSAGE_HEADER(
                    transaction_code=2231, message_length=316, error_code=4
                ),
                order_number=order_number,
                reason_code=1,
            )
        state.price = getattr(message, "price", state.price)
        state.volume = getattr(message, "volume", state.volume)
        state.remaining = state.volume
        return SpdOrderEntryMessage(
            header=MESSAGE_HEADER(
                transaction_code=2136,
                message_length=480,
                trader_id=getattr(message, "trader_id", 0),
            ),
            order_number=order_number,
            token_no=getattr(message, "token_no", 0),
            price=getattr(message, "price", state.price),
            volume=getattr(message, "volume", state.volume),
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

    # --------------------------------------------------- trimmed responses

    def _trimmed_order_entry_response(self, message: object) -> TrimmedOrderResponseMessage:
        if not isinstance(message, TrimmedOrderEntryMessage):
            request = TrimmedOrderEntryMessage()
        else:
            request = message
        order_number = self._next_order_number
        self._next_order_number += 1
        self._orders[order_number] = _OrderState(
            order_number=order_number,
            token_no=request.token_no,
            price=request.price,
            volume=request.volume,
            remaining=request.volume,
            client_ref=order_number,
            trader_id=request.trader_id,
        )
        return TrimmedOrderResponseMessage(
            transaction_code=TRIMMED_ORDER_CONFIRMATION_TR,
            order_number=order_number,
            token_no=request.token_no,
            price=request.price,
            volume=request.volume,
            total_volume_remaining=request.volume,
        )

    def _trimmed_order_modification_response(
        self, message: object
    ) -> TrimmedOrderResponseMessage:
        request = (
            message if isinstance(message, TrimmedModCxlMessage) else TrimmedModCxlMessage()
        )
        order_number = int(request.order_number)
        state = self._orders.get(order_number)
        if state is None or state.cancelled:
            return TrimmedOrderResponseMessage(
                transaction_code=TRIMMED_ORDER_CXL_CONFIRMATION_TR,
                order_number=order_number,
                reason_code=1,
            )
        state.price = request.price
        state.volume = request.volume
        state.remaining = request.volume
        return TrimmedOrderResponseMessage(
            transaction_code=TRIMMED_ORDER_MOD_CONFIRMATION_TR,
            order_number=order_number,
            token_no=state.token_no,
            price=request.price,
            volume=request.volume,
            total_volume_remaining=request.volume,
        )

    def _trimmed_order_cancellation_response(
        self, message: object
    ) -> TrimmedOrderResponseMessage:
        request = (
            message if isinstance(message, TrimmedModCxlMessage) else TrimmedModCxlMessage()
        )
        order_number = int(request.order_number)
        state = self._orders.get(order_number)
        if state is None or state.cancelled:
            return TrimmedOrderResponseMessage(
                transaction_code=TRIMMED_ORDER_CXL_CONFIRMATION_TR,
                order_number=order_number,
                reason_code=1,
            )
        state.cancelled = True
        return TrimmedOrderResponseMessage(
            transaction_code=TRIMMED_ORDER_CXL_CONFIRMATION_TR,
            order_number=order_number,
            token_no=state.token_no,
            price=state.price,
            volume=state.volume,
            total_volume_remaining=state.remaining,
        )

    # ----------------------------------------- trade mod / cancel responses

    def _trade_modification_response(self, message: object) -> object:
        if not isinstance(message, TradeInquiryMessage):
            return TradeErrorResponseMessage(
                header=MESSAGE_HEADER(
                    transaction_code=2223, message_length=234, error_code=9
                )
            )
        order = self._find_order_by_token(message.token_no)
        if order is None:
            return TradeErrorResponseMessage(
                header=MESSAGE_HEADER(
                    transaction_code=2223, message_length=234, error_code=4
                ),
                fill_number=message.fill_number,
            )
        return TradeModificationConfirmationMessage(
            header=MESSAGE_HEADER(
                transaction_code=2287, message_length=296, trader_id=message.trader_id
            ),
            response_order_number=order.order_number,
            fill_number=message.fill_number,
            fill_quantity=message.fill_quantity,
            fill_price=message.fill_price,
            token_no=message.token_no,
            price=order.price,
        )

    def _find_order_by_token(self, token_no: int) -> _OrderState | None:
        for order in self._orders.values():
            if order.token_no == token_no:
                return order
        return None

    def _trade_cancellation_response(self, message: object) -> object:
        if not isinstance(message, TradeInquiryMessage):
            return TradeErrorResponseMessage(
                header=MESSAGE_HEADER(
                    transaction_code=2223, message_length=234, error_code=9
                )
            )
        return TradeCancellationOutMessage(
            header=MESSAGE_HEADER(
                transaction_code=5441, message_length=234
            ),
            token_no=message.token_no,
            fill_number=message.fill_number,
            fill_quantity=message.fill_quantity,
            fill_price=message.fill_price,
        )

    # ----------------------------------------------------------- fill push

    async def _push_auto_fills(
        self, transcode: int, response: object, writer: asyncio.StreamWriter
    ) -> None:
        """Push unsolicited trade confirmations after an order confirmation."""
        if not self.auto_fill:
            return
        if isinstance(response, OrderConfirmationMessage):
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
        elif (
            isinstance(response, TrimmedOrderResponseMessage)
            and response.transaction_code == 20073
        ):
            order_number = int(response.order_number)
            state = self._orders.get(order_number)
            if state is None or state.remaining <= 0:
                return
            if self.fill_chunks:
                for chunk in self.fill_chunks:
                    await self._push_trimmed_fill(state, writer, quantity=chunk)
                    if state.remaining <= 0:
                        break
            else:
                await self._push_trimmed_fill(state, writer, quantity=state.remaining)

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

    async def push_bhavcopy(self) -> None:
        """Push a synthetic end-of-day bhavcopy sequence to every connected
        client: report header (1833 'H'), market statistics (1833 'R'),
        market index (1836), industry index (1837), sector index (1838) and
        the trailer (1833 'T').
        """
        sequence = [
            ReportHeaderMessage(
                header=MESSAGE_HEADER(transaction_code=1833, message_length=108),
                message_type="H",
                report_date=0,
                user_type=-1,
            ),
            ReportMarketStatsMessage(
                header=MESSAGE_HEADER(transaction_code=1833, message_length=388),
                message_type="R",
                number_of_records=1,
                mkt_stats=[
                    MktStatsData(
                        contract_desc=ContractDescription(
                            instrument_name="OPTIDX",
                            symbol="NIFTY",
                            strike_price=12000,
                            option_type="CE",
                        ),
                        market_type=1,
                        open_price=100,
                        high_price=200,
                        low_price=50,
                        closing_price=150,
                        total_quantity_traded=1000,
                        total_value_traded=1200000.0,
                        previous_close_price=140,
                        open_interest=500,
                        chg_open_interest=10,
                        indicator="AB",
                    )
                ],
            ),
            MktIndexReportMessage(
                header=MESSAGE_HEADER(transaction_code=1836, message_length=66),
                message_type="R",
                index_name="NIFTY",
                opening=100,
                high=200,
                low=50,
                closing=150,
                start=0,
            ),
            IndustryIndexReportMessage(
                header=MESSAGE_HEADER(transaction_code=1837, message_length=394),
                message_type="R",
                number_of_records=1,
                industries=[
                    IndustryIndexData(
                        industry_name="BANKING",
                        opening=100,
                        high=200,
                        low=50,
                        closing=150,
                    )
                ],
            ),
            SectorIndexReportMessage(
                header=MESSAGE_HEADER(transaction_code=1838, message_length=248),
                message_type="R",
                industry_name="FINANCE",
                number_of_records=1,
                sectors=[SectorIndexData(sector_name="PRIVATE", index_value=300)],
            ),
            ReportTrailerMessage(
                header=MESSAGE_HEADER(transaction_code=1833, message_length=46),
                message_type="T",
                number_of_packets=5,
            ),
        ]
        writers = list(self._connected_writers)
        for writer in writers:
            for message in sequence:
                await self._write_packet(writer, codec.encode(message))

    async def push_outage(
        self, *, start: bool = True, stream_number: int = 0
    ) -> None:
        """Push a DR-45 outage broadcast (5294) to every connected client.

        ``start=True`` sends a start-of-outage (status=1), ``start=False`` the
        end-of-outage (status=0). The message is recorded in the retransmission
        history so journal downloads replay it, mirroring spec Chapter 12 /
        DR-45 where a reconnecting member receives the outage state through
        the download stream.
        """
        self.outage_active = start
        for writer in list(self._connected_writers):
            await self._write_packet(
                writer, self._outage_packet(stream_number, status=1 if start else 0)
            )

    def _outage_packet(self, stream_number: int, *, status: int) -> bytes:
        """Build the 244-byte 5294 packet with a MESSAGE_HEADER (direct interface).

        The direct interface carries 5294 under a MESSAGE_HEADER (transcode at
        offset 0); the broadcast envelope path uses BCAST_HEADER instead. The
        interactive framing lets the adapter's pump (``codec.decode``) parse it
        as a :class:`BroadcastContMessage`.
        """
        buffer = bytearray(b"\x00" * 244)
        buffer[:40] = encode_header(
            MESSAGE_HEADER(transaction_code=5294, message_length=244)
        )
        struct.pack_into(">h", buffer, 40, stream_number)
        struct.pack_into(">h", buffer, 42, status)
        return bytes(buffer)

    async def push_give_up(
        self,
        order_number: int = 1,
        *,
        approve: bool = True,
        participant: str = "CM001",
    ) -> None:
        """Push a synthetic give-up confirmation to every connected client.

        Approves (4506, ``giveup_flag`` ``'A'``) or rejects (4507,
        ``giveup_flag`` ``'R'``) a Clearing-Member trade on behalf of the
        trading member (spec Chapter 14).
        """
        message = GiveUpApproveConfirmationMessage(
            header=MESSAGE_HEADER(
                transaction_code=4506 if approve else 4507,
                message_length=122,
                trader_id=0,
            ),
            reason_code=0,
            order_number=order_number,
            fill_number=1,
            instrument_name="B",
            symbol="NIFTY",
            expiry_date=19900,
            strike_price=-1,
            option_type="XX",
            fill_volume=75,
            fill_price=12000,
            broker_id="BR001",
            buy_sell=1,
            book_type=1,
            initiated_by_control="N",
            open_close="O",
            participant=participant,
            giveup_flag="A" if approve else "R",
            deleted="N",
        )
        for writer in list(self._connected_writers):
            await self._write_packet(writer, codec.encode(message))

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
        await self._write_packet(writer, codec.encode(message))

    async def _push_trimmed_fill(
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
        message = TrimmedTradeConfirmationMessage(
            transaction_code=TRIMMED_TRADE_CONFIRMATION_TR,
            log_time=0,
            trader_id=0,
            timestamp=0,
            response_order_number=state.order_number,
            broker_id="BR001",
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
            token_no=state.token_no,
            symbol="",
            open_close="O",
            book_type="N",
            last_activity_reference=0,
        )
        self._next_fill_number += 1
        await self._write_packet(writer, codec.encode(message))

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
        packet, _is_trimmed = await read_any_frame(self._reader)
        return packet

    async def close(self) -> None:
        if self._writer is not None:
            self._writer.close()
            with contextlib.suppress(ConnectionError, RuntimeError):
                await self._writer.wait_closed()
            self._writer = None
            self._reader = None

    def clear(self) -> None:
        self.sent.clear()


# ------------------------------------------------------------- broadcast


@dataclass
class BroadcastInstrumentConfig:
    """Deterministic simulated market data for one broadcast token."""

    token: int
    #: Symbol broadcast in master-data packets (defaults to token).
    symbol: str = ""
    #: Reference last price in paise (100 paise = 1 INR).
    reference_price: int = 12000
    tick_size_paise: int = 5
    depth: int = 5
    lot_size: int = 1


@dataclass
class FakeBroadcastServer:
    """Loopback TCP server streaming simulated NNF broadcast market data.

    Connects any number of broadcast clients and pushes BcastPackData
    envelopes at a fixed interval. On each tick every configured instrument
    produces a BCAST_MBO_MBP (7200) packet carrying a simulated top-of-book
    and level-2 depth, plus a BCAST_TICKER (7202) packet when a trade occurs.
    Prices follow a deterministic random walk seeded per server instance so
    tests remain reproducible.

    Like :class:`FakeExchangeServer`, this validates the broadcast codec,
    envelope packing and TCP transport; it is not a substitute for NSE.
    """

    host: str = "127.0.0.1"
    port: int = 0
    instruments: list[BroadcastInstrumentConfig] = field(default_factory=list)
    interval_seconds: float = 0.05
    seed: int = 42
    net_id: str = "2"
    master_data_interval_ticks: int = 10
    _server: asyncio.Server | None = field(default=None, repr=False)
    _writers: list[asyncio.StreamWriter] = field(default_factory=list, repr=False)
    _prices: dict[int, int] = field(default_factory=dict, repr=False)
    _volumes: dict[int, int] = field(default_factory=dict, repr=False)
    _closing: dict[int, int] = field(default_factory=dict, repr=False)
    _tick: int = field(default=0, repr=False)
    _rng: random.Random | None = field(default=None, repr=False)
    _task: asyncio.Task[None] | None = field(default=None, repr=False)
    _connections: int = field(default=0, repr=False)

    @property
    def bound_port(self) -> int:
        if self._server is None:
            raise RuntimeError("broadcast server not started")
        sock = self._server.sockets[0]
        return int(sock.getsockname()[1])

    async def start(self) -> None:
        self._server = await asyncio.start_server(
            self._handle_client, self.host, self.port
        )
        self._rng = random.Random(self.seed)
        for config in self.instruments:
            self._prices[config.token] = config.reference_price
            self._closing[config.token] = config.reference_price
            self._volumes[config.token] = 0
        self._task = asyncio.create_task(self._broadcast_loop())

    async def close(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None
        for writer in list(self._writers):
            writer.close()
            with contextlib.suppress(ConnectionError, RuntimeError):
                await writer.wait_closed()
        self._writers.clear()

    async def __aenter__(self) -> FakeBroadcastServer:
        await self.start()
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.close()

    async def _handle_client(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        self._connections += 1
        self._writers.append(writer)
        try:
            # A broadcast client sends nothing; it just consumes the stream.
            await reader.read()
        except (ConnectionError, asyncio.IncompleteReadError):
            pass
        finally:
            if writer in self._writers:
                self._writers.remove(writer)
            writer.close()
            with contextlib.suppress(ConnectionError, RuntimeError):
                await writer.wait_closed()

    async def _broadcast_loop(self) -> None:
        try:
            while True:
                self._tick += 1
                for envelope in self._next_envelopes():
                    for writer in list(self._writers):
                        writer.write(envelope)
                if self._tick % self.master_data_interval_ticks == 0:
                    for envelope in self._next_master_data_envelopes():
                        for writer in list(self._writers):
                            writer.write(envelope)
                for writer in list(self._writers):
                    await writer.drain()
                await asyncio.sleep(self.interval_seconds)
        except asyncio.CancelledError:
            pass

    def _next_envelopes(self) -> list[bytes]:
        """Return the envelopes to push on the current tick.

        Each broadcast packet is wrapped in its own envelope: BcastPackData
        carries at most 512 bytes and a single MBO_MBP or ticker packet
        already consumes most of that, so consecutive packets cannot share an
        envelope.
        """
        envelopes: list[bytes] = []
        for config in self.instruments:
            self._walk(config)
            envelopes.append(
                pack_broadcast_envelope(
                    [codec.encode(self._build_mbo_mbp(config))], net_id=self.net_id
                )
            )
            trade = self._maybe_trade(config)
            if trade is not None:
                envelopes.append(
                    pack_broadcast_envelope(
                        [codec.encode(trade)], net_id=self.net_id
                    )
                )
        return envelopes

    def _next_master_data_envelopes(self) -> list[bytes]:
        """Return Chapter 9 master-data envelopes for the current tick.

        Emitted on every :attr:`master_data_interval_ticks`-th tick: a change
        in security master (7305) for the first configured instrument, a
        market status broadcast (6511) per instrument and a continuity
        message (5294).
        """
        envelopes: list[bytes] = []
        for config in self.instruments[:1]:
            envelopes.append(
                pack_broadcast_envelope(
                    [
                        codec.encode(
                            SecurityMasterUpdateMessage(
                                header=BCAST_HEADER(
                                    transaction_code=7305,
                                    message_length=298,
                                    bc_seq_no=self._tick,
                                ),
                                token=config.token,
                                sec_info=SecInfo(
                                    instrument_name="OPTIDX",
                                    symbol=config.symbol,
                                    series="FX",
                                ),
tick_size=config.tick_size_paise,
                                 board_lot_quantity=config.lot_size,
                                 base_price=config.reference_price,
                             )
                        )
                    ],
                    net_id=self.net_id,
                )
            )
            envelopes.append(
                pack_broadcast_envelope(
                    [
                        codec.encode(
                            SpreadCombinationMasterUpdateMessage(
                                header=BCAST_HEADER(
                                    transaction_code=7309,
                                    message_length=132,
                                    bc_seq_no=self._tick,
                                ),
                                token1=config.token,
                                token2=config.token + 100000,
                                sec_info1=SecInfo(
                                    instrument_name="OPTIDX",
                                    symbol=config.symbol,
                                    series="FX",
                                    strike_price=config.reference_price,
                                ),
                                sec_info2=SecInfo(
                                    instrument_name="OPTIDX",
                                    symbol=config.symbol,
                                    series="FX",
                                    strike_price=config.reference_price
                                    + config.tick_size_paise,
                                ),
                                reference_price=config.reference_price,
                                eligibility=1,
                                delete_flag="N",
                            )
                        )
                    ],
                    net_id=self.net_id,
                )
            )
        for config in self.instruments:
            envelopes.append(
                pack_broadcast_envelope(
                    [
                        codec.encode(
                            BroadcastVctMessage(
                                header=BCAST_HEADER(
                                    transaction_code=6511,
                                    message_length=320,
                                    bc_seq_no=self._tick,
                                ),
                                token=config.token,
                                market_type=1,
                                broadcast_message_length=4,
                                broadcast_message="OPEN",
                            )
                        )
                    ],
                    net_id=self.net_id,
                )
            )
        envelopes.append(
            pack_broadcast_envelope(
                [
                    codec.encode(
                        BroadcastContMessage(
                            header=BCAST_HEADER(
                                transaction_code=5294,
                                message_length=244,
                                bc_seq_no=self._tick,
                            ),
                            stream_number=1,
                            status=1,
                        )
                    )
                ],
                net_id=self.net_id,
            )
        )
        if self.instruments:
            first = self.instruments[0]
            envelopes.append(
                pack_broadcast_envelope(
                    [
                        codec.encode(
                            SpreadMbpMessage(
                                header=BCAST_HEADER(
                                    transaction_code=7211,
                                    message_length=204,
                                    bc_seq_no=self._tick,
                                ),
                                token1=first.token,
                                token2=first.token,
                                mbp_buy=1,
                                mbp_sell=1,
                                traded_volume=self._volumes.get(first.token, 0),
                                total_traded_value=0.0,
                                mbp_buys=[
                                    SpdMbpLevel(
                                        no_orders=1,
                                        volume=first.lot_size,
                                        price=first.reference_price,
                                    )
                                ],
                                mbp_sells=[
                                    SpdMbpLevel(
                                        no_orders=1,
                                        volume=first.lot_size,
                                        price=first.reference_price
                                        + first.tick_size_paise,
                                    )
                                ],
                                last_traded_price_difference=0,
                            )
                        )
                    ],
                    net_id=self.net_id,
                )
            )
        if self.instruments:
            first = self.instruments[0]
            envelopes.append(
                pack_broadcast_envelope(
                    [
                        codec.encode(
                            BcastMarketWatchMessage(
                                header=BCAST_HEADER(
                                    transaction_code=7201,
                                    message_length=498,
                                    bc_seq_no=self._tick,
                                ),
                                no_of_records=4,
                                records=[
                                    MarketWatchRecord(
                                        token=first.token,
                                        mkt_wise_infos=[
                                            EnhncdMktWiseInfo(
                                                st_indicator=1,
                                                buy_volume=100,
                                                buy_price=first.reference_price,
                                                sell_volume=90,
                                                sell_price=first.reference_price
                                                + first.tick_size_paise,
                                                last_trade_price=first.reference_price,
                                                last_trade_time=0,
                                            )
                                        ]
                                        * 3,
                                        open_interest=0,
                                    )
                                ]
                                * 4,
                            )
                        )
                    ],
                    net_id=self.net_id,
                )
            )
            envelopes.append(
                pack_broadcast_envelope(
                    [
                        codec.encode(
                            BcastEnhncdMarketWatchMessage(
                                header=BCAST_HEADER(
                                    transaction_code=17201,
                                    message_length=492,
                                    bc_seq_no=self._tick,
                                ),
                                no_of_records=5,
                                records=[
                                    EnhncdMarketWatchRecord(
                                        token=first.token,
                                        mkt_wise_infos=[
                                            MktWiseInfo(
                                                st_indicator=1,
                                                buy_volume=200,
                                                buy_price=first.reference_price,
                                                sell_volume=150,
                                                sell_price=first.reference_price
                                                + first.tick_size_paise,
                                                last_trade_price=first.reference_price,
                                                last_trade_time=0,
                                            )
                                        ]
                                        * 3,
                                        open_interest=0,
                                    )
                                ]
                                * 5,
                            )
                        )
                    ],
                    net_id=self.net_id,
                )
            )
            envelopes.append(
                pack_broadcast_envelope(
                    [
                        codec.encode(
                            BcastIndicesMessage(
                                header=BCAST_HEADER(
                                    transaction_code=7207,
                                    message_length=468,
                                    bc_seq_no=self._tick,
                                ),
                                number_of_records=6,
                                records=[
                                    MsIndices(
                                        index_name=f"NIFTY {i}",
                                        index_value=24000 + i,
                                        opening_index=23950 + i,
                                        closing_index=24000 + i,
                                        net_change_indicator="U",
                                    )
                                    for i in range(6)
                                ],
                            )
                        )
                    ],
                    net_id=self.net_id,
                )
            )
            envelopes.append(
                pack_broadcast_envelope(
                    [
                        codec.encode(
                            BcastIndustryIndicesMessage(
                                header=BCAST_HEADER(
                                    transaction_code=7203,
                                    message_length=442,
                                    bc_seq_no=self._tick,
                                ),
                                no_of_recs=20,
                                records=[
                                    IndustryIndices(
                                        industry_name=f"INDUSTRY {i:02d}",
                                        index_value=1000 + i,
                                    )
                                    for i in range(20)
                                ],
                            )
                        )
                    ],
                    net_id=self.net_id,
                )
            )
            envelopes.append(
                pack_broadcast_envelope(
                    [
                        codec.encode(
                            BcastLimitPriceProtectionRangeMessage(
                                header=BCAST_HEADER(
                                    transaction_code=7220,
                                    message_length=344,
                                    bc_seq_no=self._tick,
                                ),
                                msg_count=25,
                                details=[
                                    LimitPriceProtectionRangeDetails(
                                        token_number=first.token,
                                        high_exec_band=first.reference_price
                                        + first.tick_size_paise,
                                        low_exec_band=first.reference_price
                                        - first.tick_size_paise,
                                    )
                                ]
                                * 25,
                            )
                        )
                    ],
                    net_id=self.net_id,
                )
            )
            envelopes.append(
                pack_broadcast_envelope(
                    [
                        codec.encode(
                            BcastCasRefPriceMessage(
                                header=BCAST_HEADER(
                                    transaction_code=7338,
                                    message_length=422,
                                    bc_seq_no=self._tick,
                                ),
                                number_of_records=10,
                                records=[
                                    TokenAndRefPrice(
                                        sec_info=SecInfo(
                                            instrument_name="OPTIDX",
                                            symbol=first.symbol,
                                            series="FX",
                                        ),
                                        token=first.token,
                                        reference_price=first.reference_price,
                                    )
                                ]
                                * 10,
                            )
                        )
                    ],
                    net_id=self.net_id,
                )
            )
            envelopes.append(
                pack_broadcast_envelope(
                    [
                        codec.encode(
                            BroadcastSystemInfoMessage(
                                header=BCAST_HEADER(
                                    transaction_code=7206,
                                    message_length=106,
                                    bc_seq_no=self._tick,
                                ),
                                market_status=MarketStatus(),
                                ex_market_status=MarketStatus(),
                                pl_market_status=MarketStatus(),
                                update_portfolio="Y",
                                market_index=1,
                                default_settlement_normal=1,
                                default_settlement_spot=1,
                                default_settlement_auction=1,
                                competitor_period=30,
                                solicitor_period=15,
                                warning_percent=10,
                                volume_freeze_percent=20,
                                snap_quote_time=1,
                                board_lot_quantity=first.lot_size,
                                tick_size=first.tick_size_paise,
                                maximum_gtc_days=365,
                                disclosed_quantity_percent_allowed=50,
                                risk_free_interest_rate=7,
                            )
                        )
                    ],
                    net_id=self.net_id,
                )
            )
        return envelopes

    def _walk(self, config: BroadcastInstrumentConfig) -> None:
        rng = self._rng
        assert rng is not None
        current = self._prices[config.token]
        step = rng.randint(-4, 4) * config.tick_size_paise
        self._prices[config.token] = max(config.tick_size_paise, current + step)

    def _maybe_trade(self, config: BroadcastInstrumentConfig) -> BcastTickerMessage | None:
        rng = self._rng
        assert rng is not None
        if rng.random() > 0.7:
            return None
        fill_volume = rng.randint(1, 50) * config.lot_size
        self._volumes[config.token] += fill_volume
        return BcastTickerMessage(
            header=BCAST_HEADER(
                transaction_code=7202,
                message_length=484,
                bc_seq_no=self._tick,
            ),
            number_of_records=1,
            records=[
                TickerIndexInfo(
                    token=config.token,
                    market_type=1,
                    fill_price=self._prices[config.token],
                    fill_volume=fill_volume,
                    open_interest=0,
                )
            ],
        )

    def _build_mbo_mbp(self, config: BroadcastInstrumentConfig) -> BcastMboMbpMessage:
        rng = self._rng
        assert rng is not None
        price = self._prices[config.token]
        half_tick = config.tick_size_paise // 2

        bids = [
            MbpInfo(
                quantity=rng.randint(1, 200) * config.lot_size,
                price=price - (i + 1) * config.tick_size_paise,
                no_of_orders=rng.randint(1, 9),
            )
            for i in range(config.depth)
        ]
        asks = [
            MbpInfo(
                quantity=rng.randint(1, 200) * config.lot_size,
                price=price + (i + 1) * config.tick_size_paise,
                no_of_orders=rng.randint(1, 9),
            )
            for i in range(config.depth)
        ]
        mbo = [
            MboInfo(
                trader_id=rng.randint(1, 99),
                quantity=rng.randint(1, 25) * config.lot_size,
                price=price + rng.randint(-2, 2) * config.tick_size_paise,
                min_fill_qty=config.lot_size,
            )
            for _ in range(5)
        ]

        return BcastMboMbpMessage(
            header=BCAST_HEADER(
                transaction_code=7200,
                message_length=410,
                bc_seq_no=self._tick,
            ),
            token=config.token,
            book_type=1,
            trading_status=1,
            volume_traded_today=self._volumes[config.token],
            last_traded_price=price,
            last_trade_quantity=0,
            average_trade_price=price,
            mbp_records=bids + asks,
            mbo_records=mbo,
            total_buy_quantity=sum(rec.quantity for rec in bids),
            total_sell_quantity=sum(rec.quantity for rec in asks),
            closing_price=self._closing[config.token],
            open_price=self._closing[config.token] - half_tick,
            high_price=price + config.tick_size_paise,
            low_price=price - config.tick_size_paise,
        )

    def build_only_mbp(self, config: BroadcastInstrumentConfig) -> bytes:
        """Manually build a single BCAST_ONLY_MBP (7208) envelope."""
        rng = self._rng
        assert rng is not None
        price = self._prices[config.token]
        bids = [
            MbpInformation(
                quantity=rng.randint(1, 200),
                price=price - (i + 1) * config.tick_size_paise,
                number_of_orders=rng.randint(1, 9),
                bb_buy_sell_flag=1,
            )
            for i in range(config.depth)
        ]
        asks = [
            MbpInformation(
                quantity=rng.randint(1, 200),
                price=price + (i + 1) * config.tick_size_paise,
                number_of_orders=rng.randint(1, 9),
                bb_buy_sell_flag=2,
            )
            for i in range(config.depth)
        ]
        record = OnlyMbpData(
            token=config.token,
            book_type=1,
            trading_status=1,
            volume_traded_today=self._volumes[config.token],
            last_traded_price=price,
            mbp_information=bids + asks,
            total_buy_quantity=sum(rec.quantity for rec in bids),
            total_sell_quantity=sum(rec.quantity for rec in asks),
            closing_price=self._closing[config.token],
        )
        message = BcastOnlyMbpMessage(
            header=BCAST_HEADER(transaction_code=7208, message_length=470),
            no_of_records=1,
            records=[record],
        )
        return pack_broadcast_envelope([codec.encode(message)], net_id=self.net_id)


class LoopbackBroadcastTransport:
    """TCP loopback client that consumes broadcast envelopes.

    The exchange pushes envelopes on connect; this transport reads the next
    fixed-size BcastPackData envelope on demand.
    """

    def __init__(self, port: int, host: str = "127.0.0.1") -> None:
        self.port = port
        self.host = host
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._envelopes: list[bytes] = []

    @property
    def envelope_count(self) -> int:
        return len(self._envelopes)

    async def connect(self) -> None:
        self._reader, self._writer = await asyncio.open_connection(self.host, self.port)

    async def receive_envelope(self) -> bytes:
        """Read the next 516-byte broadcast envelope."""
        if self._reader is None:
            raise RuntimeError("broadcast transport not connected")
        data = await _read_exact(self._reader, 516)
        self._envelopes.append(data)
        return data

    async def close(self) -> None:
        if self._writer is not None:
            self._writer.close()
            with contextlib.suppress(ConnectionError, RuntimeError):
                await self._writer.wait_closed()
            self._writer = None
            self._reader = None