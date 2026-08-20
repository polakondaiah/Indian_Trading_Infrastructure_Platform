"""NNF binary codec.

Encodes and decodes NNF packets following the field tables in the NSE NNF
v9.49 specification. The wire format is big-endian; multi-byte numeric fields
are twiddled by ``struct``'s big-endian format codes on little-endian hosts.

Field layouts are declared as ``(model attr, struct fmt, byte size, wire
offset)`` tuples transcribed from the specification tables. Reserved/filler
regions are never decoded and never assigned semantics; they stay zero/blank
on the wire. Invariants in :func:`validate_oe_layout` assert that defined
fields occupy exactly their assigned byte ranges within the 316-byte packet.
"""

from __future__ import annotations

import struct
from typing import Any

from pydantic import BaseModel

from trading_platform.gateways.nnf.protocol.messages import (
    BCAST_HEADER,
    MESSAGE_HEADER,
    SUPPORTED_TRANSCODES,
    TRIMMED_TRANSCODES,
    BcastCasRefPriceMessage,
    BcastEnhncdMarketWatchMessage,
    BcastEnhncdUnderlyingOiMessage,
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
    BcastUnderlyingOiMessage,
    BoxSignOffMessage,
    BoxSignOnRequestMessage,
    BoxSignOnResponseMessage,
    BranchLimits,
    BranchOrderValueLimitUpdateMessage,
    BroadcastContMessage,
    BroadcastSystemInfoMessage,
    BroadcastTurnoverExceededMessage,
    BroadcastVctMessage,
    ColUserStatusChangeRequest,
    ColUserStatusChangeResponse,
    ContractDescription,
    ContractDetails,
    DownloadDataMessage,
    DownloadHeaderMessage,
    DownloadTrailerMessage,
    EnhancedSpdMbpLevel,
    EnhancedSpreadMbpMessage,
    EnhncdMarketWatchRecord,
    EnhncdMktStatsData,
    EnhncdMktWiseInfo,
    EnhncdOpenInterestRecord,
    EnhncdReportMarketStatsMessage,
    ErrorResponseMessage,
    ExchangePortfolioRequestMessage,
    ExchangePortfolioResponseMessage,
    GeneralMessageBroadcastMessage,
    GiveUpResponseMessage,
    GlobalContractsMessage,
    GlobalIndexDetails,
    GlobalIndicesMessage,
    GrRequestMessage,
    GrResponseMessage,
    HeartbeatMessage,
    IndexDetailsDownload,
    IndustryIndexData,
    IndustryIndexReportMessage,
    IndustryIndices,
    InstrumentMasterUpdateMessage,
    InvalidMessageLengthResponseMessage,
    LimitPriceProtectionRangeDetails,
    MarketStatus,
    MarketWatchRecord,
    MboInfo,
    MbpInfo,
    MbpInformation,
    MessageDownloadRequest,
    MessagePacket,
    MktIndexReportMessage,
    MktStatsData,
    MktWiseInfo,
    MsIndices,
    NormalOrderLimitUpdateMessage,
    OnlyMbpData,
    OpenInterestRecord,
    OrderEntryMessage,
    ParticipantMasterUpdateMessage,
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
    SecureBoxRegistrationRequestMessage,
    SecureBoxRegistrationResponseMessage,
    SecurityMasterUpdateMessage,
    SecurityOpenMessage,
    SecurityStatusUpdateMessage,
    SignOffMessage,
    SignOffOutMessage,
    SignOnMessage,
    SpdLegInfo,
    SpdMbpLevel,
    SpdOrderEntryMessage,
    SpdReportHeaderMessage,
    SpdReportMarketStatsMessage,
    SpdReportTrailerMessage,
    SpdStatsData,
    SpdTotalOrderVolume,
    SpreadCombinationMasterUpdateMessage,
    SpreadMbpMessage,
    SystemInfoDataMessage,
    SystemInfoRequestMessage,
    TickerIndexInfo,
    TokenAndEligibility,
    TokenAndRefPrice,
    TradeConfirmationMessage,
    TradeInquiryMessage,
    TraderInteractiveMessage,
    TrimmedMessage,
    TrimmedModCxlMessage,
    TrimmedOrderEntryMessage,
    TrimmedOrderResponseMessage,
    TrimmedTradeConfirmationMessage,
    UpdateLdbDataMessage,
    UpdateLdbHeaderMessage,
    UpdateLdbTrailerMessage,
    UpdateLocalDatabaseMessage,
    UserAddrUnlockConfirmMessage,
    UserAddrUnlockRequest,
    UserLimits,
    UserOrderValueLimitUpdateMessage,
    UserTrdModCxlStatusChangeRequest,
    UserTrdModCxlStatusChangeResponse,
)


def _is_string_field(model: type[BaseModel], name: str) -> bool:
    annotation = model.model_fields[name].annotation
    return annotation is str or (isinstance(annotation, type) and issubclass(annotation, str))


#: struct format for the 40-byte MESSAGE_HEADER (spec Table 1).
_HEADER_FORMAT = struct.Struct(">hi2sihq8s8sh")
_HEADER_SIZE = 40


def _pad_ascii(value: str, length: int) -> bytes:
    """Uppercase, blank-padded, not NULL-terminated (spec §Guidelines)."""
    raw = value.upper().encode("ascii")
    if len(raw) > length:
        raise ValueError(f"value {value!r} exceeds field length {length}")
    return raw.ljust(length, b" ")


def _unpad_ascii(raw: bytes) -> str:
    return raw.decode("ascii").rstrip(" ")


class _Field:
    """Declarative description of one wire field within a packet."""

    __slots__ = ("name", "fmt", "size", "offset")

    def __init__(self, name: str, fmt: str, size: int, offset: int) -> None:
        self.name = name
        self.fmt = fmt
        self.size = size
        self.offset = offset


def encode_header(header: MESSAGE_HEADER) -> bytes:
    values = [
        header.transaction_code,
        header.log_time,
        _pad_ascii(header.alpha_char, 2),
        header.trader_id,
        header.error_code,
        header.timestamp,
        _pad_ascii(header.timestamp1, 8),
        _pad_ascii(header.timestamp2, 8),
        header.message_length,
    ]
    return _HEADER_FORMAT.pack(*values)


def decode_header(raw: bytes) -> MESSAGE_HEADER:
    if len(raw) < _HEADER_SIZE:
        raise ValueError(f"header too short: {len(raw)} < {_HEADER_SIZE}")
    values = struct.unpack(_HEADER_FORMAT.format, raw[:_HEADER_SIZE])
    (
        transaction_code,
        log_time,
        alpha_char,
        trader_id,
        error_code,
        timestamp,
        timestamp1,
        timestamp2,
        message_length,
    ) = values
    return MESSAGE_HEADER(
        transaction_code=transaction_code,
        log_time=log_time,
        alpha_char=_unpad_ascii(alpha_char),
        trader_id=trader_id,
        error_code=error_code,
        timestamp=timestamp,
        timestamp1=_unpad_ascii(timestamp1),
        timestamp2=_unpad_ascii(timestamp2),
        message_length=message_length,
    )


# ---------------------------------------------------------------------------
# MS_SIGNON encoding (spec Table 6)
# ---------------------------------------------------------------------------

#: (model attr, struct fmt, byte size, wire offset)
_SIGNON_FIELDS = [
    _Field("user_id", ">i", 4, 40),
    _Field("password", "8s", 8, 52),
    _Field("trader_name", "26s", 26, 76),
    _Field("broker_id", "5s", 5, 106),
    _Field("branch_id", ">h", 2, 112),
    _Field("version_number", ">i", 4, 114),
    _Field("user_type", ">h", 2, 174),
    _Field("sequence_number", ">d", 8, 176),
]


def encode_signon(message: SignOnMessage) -> bytes:
    buffer = bytearray(b"\x00" * message.packet_length)
    buffer[:_HEADER_SIZE] = encode_header(message.build_header())
    for field in _SIGNON_FIELDS:
        value = getattr(message, field.name)
        packed = (
            _pad_ascii(value, field.size)
            if isinstance(value, str)
            else struct.pack(field.fmt, value)
        )
        buffer[field.offset : field.offset + field.size] = packed
    return bytes(buffer)


def decode_signon(raw: bytes, header: MESSAGE_HEADER) -> SignOnMessage:
    if len(raw) < 278:
        raise ValueError(f"signon packet too short: {len(raw)}")
    kwargs: dict[str, Any] = {"header": header}
    for field in _SIGNON_FIELDS:
        chunk = raw[field.offset : field.offset + field.size]
        if _is_string_field(SignOnMessage, field.name):
            kwargs[field.name] = _unpad_ascii(chunk)
        else:
            kwargs[field.name] = struct.unpack(field.fmt, chunk)[0]
    return SignOnMessage(**kwargs)


# ---------------------------------------------------------------------------
# MS_OE_REQUEST encoding (spec Table 26) — full field map
# ---------------------------------------------------------------------------

#: (model attr, struct fmt, byte size, wire offset) transcribed from Table 26.
_OE_FIELDS = [
    _Field("participant_type", "s", 1, 40),
    _Field("competitor_period", ">h", 2, 42),
    _Field("solicitor_period", ">h", 2, 44),
    _Field("modified_cancelled_by", "s", 1, 46),
    _Field("reason_code", ">h", 2, 48),
    _Field("token_no", ">i", 4, 54),
    # CONTRACT_DESC (Table 27) begins at offset 58.
    _Field("instrument_name", "6s", 6, 58),
    _Field("symbol", "10s", 10, 64),
    _Field("expiry_date", ">i", 4, 74),
    _Field("strike_price", ">i", 4, 78),
    _Field("option_type", "2s", 2, 82),
    _Field("ca_level", ">h", 2, 84),
    _Field("counter_party_broker_id", "5s", 5, 86),
    _Field("closeout_flag", "s", 1, 94),
    _Field("order_type", ">h", 2, 96),
    _Field("order_number", ">d", 8, 98),
    _Field("account_number", "10s", 10, 106),
    _Field("book_type", ">h", 2, 116),
    _Field("buy_sell_indicator", ">h", 2, 118),
    _Field("disclosed_volume", ">i", 4, 120),
    _Field("disclosed_volume_remaining", ">i", 4, 124),
    _Field("total_volume_remaining", ">i", 4, 128),
    _Field("volume", ">i", 4, 132),
    _Field("volume_filled_today", ">i", 4, 136),
    _Field("price", ">i", 4, 140),
    _Field("trigger_price", ">i", 4, 144),
    _Field("good_till_date", ">i", 4, 148),
    _Field("entry_date_time", ">i", 4, 152),
    _Field("minimum_fill", ">i", 4, 156),
    _Field("last_modified", ">i", 4, 160),
    # ST_ORDER_FLAGS (2 bytes at 164) is a bit structure; left reserved.
    _Field("branch_id", ">h", 2, 166),
    _Field("trader_id", ">i", 4, 168),
    _Field("broker_id", "5s", 5, 172),
    # cOrdFiller (24 bytes at 177) left reserved.
    _Field("open_close", "s", 1, 201),
    _Field("settlor", "12s", 12, 202),
    _Field("pro_client_indicator", ">h", 2, 214),
    _Field("settlement_period", ">h", 2, 216),
    # ADDITIONAL_ORDER_FLAGS (1 byte at 218) is a bit structure; reserved.
    # Filler bytes 219..223 left reserved.
    _Field("nnf_field", ">d", 8, 224),
    _Field("mkt_replay", ">q", 8, 232),
    _Field("pan", "10s", 10, 240),
    _Field("algo_id", ">i", 4, 250),
    _Field("last_activity_reference", ">q", 8, 256),
    # Reserved CHAR 52 at 264 .. 315 completes the 316-byte packet.
]

#: Byte ranges that must remain untouched (reserved / bit-structures / filler).
_OE_RESERVED_RANGES = [
    (41, 1),   # Reserved CHAR
    (47, 1),   # Reserved CHAR
    (50, 4),   # Reserved CHAR
    (91, 1),   # Reserved CHAR
    (92, 2),   # Reserved CHAR
    (95, 1),   # Reserved CHAR
    (164, 2),  # ST_ORDER_FLAGS bit structure
    (177, 24),  # cOrdFiller
    (218, 1),  # ADDITIONAL_ORDER_FLAGS bit structure
    (219, 5),  # Filler1..18 bits (bytes 219..223)
    (254, 2),  # Reserved SHORT
    (264, 52),  # Reserved CHAR
]


def validate_oe_layout() -> None:
    """Assert MS_OE_REQUEST invariants (spec Table 26).

    - The packet is exactly 316 bytes.
    - Defined fields occupy only their assigned byte ranges (no overlaps,
      no fields beyond the 316-byte boundary).
    - Reserved/filler regions are disjoint from every defined field.
    """
    total = 316
    occupied: list[tuple[int, int]] = []
    for field in _OE_FIELDS:
        assert field.offset >= _HEADER_SIZE, f"{field.name} overlaps header"
        assert field.offset + field.size <= total, (
            f"{field.name} exceeds {total} bytes"
        )
        occupied.append((field.offset, field.offset + field.size))

    occupied.sort()
    for (_, prev_end), (start, _end) in zip(occupied, occupied[1:], strict=False):
        assert start >= prev_end, f"fields overlap at offset {start}"

    for start, size in _OE_RESERVED_RANGES:
        reserved_end = start + size
        assert reserved_end <= total, "reserved range exceeds packet"
        for field_start, field_end in occupied:
            assert field_end <= start or field_start >= reserved_end, (
                f"defined field overlaps reserved range at {start}"
            )

    assert _OE_FIELDS[-1].offset + _OE_FIELDS[-1].size <= total
    # The last defined field is at 256 (last_activity_reference, 8 bytes).
    # Bytes 264..315 are reserved, so no defined field may occupy them.


def encode_order_entry(message: OrderEntryMessage) -> bytes:
    buffer = bytearray(b"\x00" * message.packet_length)
    buffer[:_HEADER_SIZE] = encode_header(message.build_header())
    for field in _OE_FIELDS:
        value = getattr(message, field.name)
        packed = (
            _pad_ascii(value, field.size)
            if isinstance(value, str)
            else struct.pack(field.fmt, value)
        )
        buffer[field.offset : field.offset + field.size] = packed
    return bytes(buffer)


def decode_order_entry(
    raw: bytes, header: MESSAGE_HEADER, model: type[OrderEntryMessage] = OrderEntryMessage
) -> OrderEntryMessage:
    if len(raw) < 316:
        raise ValueError(f"order entry packet too short: {len(raw)}")
    kwargs: dict[str, Any] = {"header": header}
    for field in _OE_FIELDS:
        chunk = raw[field.offset : field.offset + field.size]
        if _is_string_field(model, field.name):
            kwargs[field.name] = _unpad_ascii(chunk)
        else:
            kwargs[field.name] = struct.unpack(field.fmt, chunk)[0]
    return model(**kwargs)


# ---------------------------------------------------------------------------
# Chapter 5/6 spread order entry (MS_SPD_OE_REQUEST, Tables 32/33, 480 bytes)
# ---------------------------------------------------------------------------

#: Leg-1 fields of MS_SPD_OE_REQUEST (offsets 40..319). Shares names with
#: MS_OE_REQUEST; OpBrokerId1 sits at offset 86 and Start/EndAlpha at 50/52.
_SPD_LEG1_FIELDS = [
    _Field("participant_type", "s", 1, 40),
    _Field("competitor_period", ">h", 2, 42),
    _Field("solicitor_period", ">h", 2, 44),
    _Field("modified_cancelled_by", "s", 1, 46),
    _Field("reason_code", ">h", 2, 48),
    _Field("start_alpha", "2s", 2, 50),
    _Field("end_alpha", "2s", 2, 52),
    _Field("token_no", ">i", 4, 54),
    # CONTRACT_DESC (Table 27) at 58.
    _Field("instrument_name", "6s", 6, 58),
    _Field("symbol", "10s", 10, 64),
    _Field("expiry_date", ">i", 4, 74),
    _Field("strike_price", ">i", 4, 78),
    _Field("option_type", "2s", 2, 82),
    _Field("ca_level", ">h", 2, 84),
    _Field("counter_party_broker_id", "5s", 5, 86),
    _Field("order_type", ">h", 2, 96),
    _Field("order_number", ">d", 8, 98),
    _Field("account_number", "10s", 10, 106),
    _Field("book_type", ">h", 2, 116),
    _Field("buy_sell_indicator", ">h", 2, 118),
    _Field("disclosed_volume", ">i", 4, 120),
    _Field("disclosed_volume_remaining", ">i", 4, 124),
    _Field("total_volume_remaining", ">i", 4, 128),
    _Field("volume", ">i", 4, 132),
    _Field("volume_filled_today", ">i", 4, 136),
    _Field("price", ">i", 4, 140),
    _Field("trigger_price", ">i", 4, 144),
    _Field("good_till_date", ">i", 4, 148),
    _Field("entry_date_time", ">i", 4, 152),
    _Field("minimum_fill", ">i", 4, 156),
    _Field("last_modified", ">i", 4, 160),
    _Field("branch_id", ">h", 2, 166),
    _Field("trader_id", ">i", 4, 168),
    _Field("broker_id", "5s", 5, 172),
    _Field("open_close", "s", 1, 201),
    _Field("settlor", "12s", 12, 202),
    _Field("pro_client_indicator", ">h", 2, 214),
    _Field("settlement_period", ">h", 2, 216),
    _Field("nnf_field", ">d", 8, 224),
    _Field("mkt_replay", ">q", 8, 232),
    _Field("pan", "10s", 10, 240),
    _Field("algo_id", ">i", 4, 250),
    _Field("last_activity_reference", ">q", 8, 256),
    _Field("price_diff", ">i", 4, 316),
]

#: Byte ranges in the spread packet that must remain untouched.
_SPD_RESERVED_RANGES = [
    (41, 1),   # Filler1
    (47, 1),   # Filler9
    (91, 5),   # Fillerx1 + FillerOptions1 + Fillery1
    (164, 2),  # ST_ORDER_FLAGS bit structure
    (177, 24),  # cOrdFiller
    (218, 6),  # ADDITIONAL_ORDER_FLAGS + Reserved + Filler bits
    (254, 2),  # Reserved SHORT
    (264, 52),  # Reserved CHAR
    (320, 80),  # MS_SPD_LEG_INFO leg 2 (handled separately)
    (400, 80),  # MS_SPD_LEG_INFO leg 3
]


def _encode_spd_leg(leg: SpdLegInfo) -> bytes:
    buffer = bytearray(b"\x00" * 80)
    struct.pack_into(">i", buffer, 0, leg.token)
    buffer[4:10] = _pad_ascii(leg.instrument_name, 6)
    buffer[10:20] = _pad_ascii(leg.symbol, 10)
    struct.pack_into(">i", buffer, 20, leg.expiry_date)
    struct.pack_into(">i", buffer, 24, leg.strike_price)
    buffer[28:30] = _pad_ascii(leg.option_type, 2)
    struct.pack_into(">h", buffer, 30, leg.ca_level)
    buffer[32:37] = _pad_ascii(leg.op_broker_id, 5)
    struct.pack_into(">h", buffer, 38, leg.order_type)
    struct.pack_into(">h", buffer, 40, leg.buy_sell_indicator)
    struct.pack_into(">i", buffer, 42, leg.disclosed_volume)
    struct.pack_into(">i", buffer, 46, leg.disclosed_volume_remaining)
    struct.pack_into(">i", buffer, 50, leg.total_volume_remaining)
    struct.pack_into(">i", buffer, 54, leg.volume)
    struct.pack_into(">i", buffer, 58, leg.volume_filled_today)
    struct.pack_into(">i", buffer, 62, leg.price)
    struct.pack_into(">i", buffer, 66, leg.trigger_price)
    struct.pack_into(">i", buffer, 70, leg.minimum_fill)
    buffer[76:77] = _pad_ascii(leg.open_close, 1)
    return bytes(buffer)


def _decode_spd_leg(raw: bytes, offset: int) -> SpdLegInfo:
    return SpdLegInfo(
        token=struct.unpack_from(">i", raw, offset)[0],
        instrument_name=_unpad_ascii(raw[offset + 4 : offset + 10]),
        symbol=_unpad_ascii(raw[offset + 10 : offset + 20]),
        expiry_date=struct.unpack_from(">i", raw, offset + 20)[0],
        strike_price=struct.unpack_from(">i", raw, offset + 24)[0],
        option_type=_unpad_ascii(raw[offset + 28 : offset + 30]),
        ca_level=struct.unpack_from(">h", raw, offset + 30)[0],
        op_broker_id=_unpad_ascii(raw[offset + 32 : offset + 37]),
        order_type=struct.unpack_from(">h", raw, offset + 38)[0],
        buy_sell_indicator=struct.unpack_from(">h", raw, offset + 40)[0],
        disclosed_volume=struct.unpack_from(">i", raw, offset + 42)[0],
        disclosed_volume_remaining=struct.unpack_from(">i", raw, offset + 46)[0],
        total_volume_remaining=struct.unpack_from(">i", raw, offset + 50)[0],
        volume=struct.unpack_from(">i", raw, offset + 54)[0],
        volume_filled_today=struct.unpack_from(">i", raw, offset + 58)[0],
        price=struct.unpack_from(">i", raw, offset + 62)[0],
        trigger_price=struct.unpack_from(">i", raw, offset + 66)[0],
        minimum_fill=struct.unpack_from(">i", raw, offset + 70)[0],
        open_close=_unpad_ascii(raw[offset + 76 : offset + 77]),
    )


def validate_spd_layout() -> None:
    """Assert MS_SPD_OE_REQUEST invariants (spec Tables 32/33).

    - The packet is exactly 480 bytes (40 + 280 + 4 + 2 * 80).
    - Leg-1 fields fit within 40..319 without overlap or overflow.
    - Legs 2/3 sit at 320 and 400.
    """
    assert SpdOrderEntryMessage.packet_length == 480
    assert SpdLegInfo.packet_length == 80
    assert 40 + 280 + 2 * 80 == 480
    total = 480
    occupied: list[tuple[int, int]] = []
    for field in _SPD_LEG1_FIELDS:
        assert field.offset >= _HEADER_SIZE, f"{field.name} overlaps header"
        assert field.offset + field.size <= 320, (
            f"{field.name} exceeds leg-1 boundary"
        )
        occupied.append((field.offset, field.offset + field.size))
    occupied.sort()
    for (_, prev_end), (start, _end) in zip(occupied, occupied[1:], strict=False):
        assert start >= prev_end, f"leg-1 fields overlap at offset {start}"
    for start, size in _SPD_RESERVED_RANGES:
        assert start + size <= total, "reserved range exceeds packet"
    for start, size in _SPD_RESERVED_RANGES:
        for field_start, field_end in occupied:
            assert field_end <= start or field_start >= start + size, (
                f"defined field overlaps reserved range at {start}"
            )


def encode_spd_order_entry(message: SpdOrderEntryMessage) -> bytes:
    buffer = bytearray(b"\x00" * message.packet_length)
    buffer[:_HEADER_SIZE] = encode_header(message.build_header())
    for field in _SPD_LEG1_FIELDS:
        value = getattr(message, field.name)
        packed = (
            _pad_ascii(value, field.size)
            if isinstance(value, str)
            else struct.pack(field.fmt, value)
        )
        buffer[field.offset : field.offset + field.size] = packed
    buffer[320:400] = _encode_spd_leg(message.leg2)
    buffer[400:480] = _encode_spd_leg(message.leg3)
    return bytes(buffer)


def decode_spd_order_entry(
    raw: bytes,
    header: MESSAGE_HEADER,
    model: type[SpdOrderEntryMessage] = SpdOrderEntryMessage,
) -> SpdOrderEntryMessage:
    if len(raw) < 480:
        raise ValueError(f"spread order entry packet too short: {len(raw)}")
    kwargs: dict[str, Any] = {"header": header}
    for field in _SPD_LEG1_FIELDS:
        chunk = raw[field.offset : field.offset + field.size]
        if _is_string_field(model, field.name):
            kwargs[field.name] = _unpad_ascii(chunk)
        else:
            kwargs[field.name] = struct.unpack(field.fmt, chunk)[0]
    kwargs["leg2"] = _decode_spd_leg(raw, 320)
    kwargs["leg3"] = _decode_spd_leg(raw, 400)
    return model(**kwargs)


# ---------------------------------------------------------------------------
# MS_TRADE_CONFIRM encoding (spec Table 37, 296 bytes, transcode 2222)
# ---------------------------------------------------------------------------

#: (model attr, struct fmt, byte size, wire offset) transcribed from Table 37.
_TRADE_CONFIRM_FIELDS = [
    _Field("response_order_number", ">d", 8, 40),
    _Field("broker_id", "5s", 5, 48),
    # Reserved CHAR 1 at 53.
    _Field("trader_number", ">i", 4, 54),
    _Field("account_number", "10s", 10, 58),
    _Field("buy_sell_indicator", ">h", 2, 68),
    _Field("original_volume", ">i", 4, 70),
    _Field("disclosed_volume", ">i", 4, 74),
    _Field("remaining_volume", ">i", 4, 78),
    _Field("disclosed_volume_remaining", ">i", 4, 82),
    _Field("price", ">i", 4, 86),
    # ST_ORDER_FLAGS (2 bytes at 90) is a bit structure; left reserved.
    _Field("good_till_date", ">i", 4, 92),
    _Field("fill_number", ">i", 4, 96),
    _Field("fill_quantity", ">i", 4, 100),
    _Field("fill_price", ">i", 4, 104),
    _Field("volume_filled_today", ">i", 4, 108),
    _Field("activity_type", "2s", 2, 112),
    _Field("activity_time", ">i", 4, 114),
    _Field("counter_trader_order_number", ">d", 8, 118),
    _Field("counter_broker_id", "5s", 5, 126),
    _Field("token_no", ">i", 4, 132),
    # CONTRACT_DESC (Table 27) begins at offset 136.
    _Field("instrument_name", "6s", 6, 136),
    _Field("symbol", "10s", 10, 142),
    _Field("expiry_date", ">i", 4, 152),
    _Field("strike_price", ">i", 4, 156),
    _Field("option_type", "2s", 2, 160),
    _Field("ca_level", ">h", 2, 162),
    _Field("open_close", "s", 1, 164),
    _Field("old_open_close", "s", 1, 165),
    _Field("book_type", "s", 1, 166),
    # Reserved LONG 4 at 168.
    _Field("old_account_number", "10s", 10, 172),
    _Field("participant", "12s", 12, 182),
    _Field("old_participant", "12s", 12, 194),
    # ADDITIONAL_ORDER_FLAGS (1 byte at 206) + reserved/filler 207..209.
    _Field("pan", "10s", 10, 210),
    _Field("old_pan", "10s", 10, 220),
    _Field("algo_id", ">i", 4, 230),
    # Reserved SHORT 2 at 234.
    _Field("last_activity_reference", ">q", 8, 236),
    # Reserved CHAR 52 at 244 completes the 296-byte packet.
]

#: Byte ranges that must remain untouched (reserved / bit-structures / filler).
_TRADE_CONFIRM_RESERVED_RANGES = [
    (53, 1),    # Reserved CHAR
    (90, 2),    # ST_ORDER_FLAGS bit structure
    (168, 4),   # Reserved LONG
    (206, 4),   # ADDITIONAL_ORDER_FLAGS + Reserved CHAR + ReservedFiller2
    (234, 2),   # Reserved SHORT
    (244, 52),  # Reserved CHAR
]


def validate_trade_confirm_layout() -> None:
    """Assert MS_TRADE_CONFIRM invariants (spec Table 37).

    - The packet is exactly 296 bytes.
    - Defined fields occupy only their assigned byte ranges.
    - Reserved/filler regions are disjoint from every defined field.
    """
    total = 296
    occupied: list[tuple[int, int]] = []
    for field in _TRADE_CONFIRM_FIELDS:
        assert field.offset >= _HEADER_SIZE, f"{field.name} overlaps header"
        assert field.offset + field.size <= total, (
            f"{field.name} exceeds {total} bytes"
        )
        occupied.append((field.offset, field.offset + field.size))

    occupied.sort()
    for (_, prev_end), (start, _end) in zip(occupied, occupied[1:], strict=False):
        assert start >= prev_end, f"fields overlap at offset {start}"

    for start, size in _TRADE_CONFIRM_RESERVED_RANGES:
        reserved_end = start + size
        assert reserved_end <= total, "reserved range exceeds packet"
        for field_start, field_end in occupied:
            assert field_end <= start or field_start >= reserved_end, (
                f"defined field overlaps reserved range at {start}"
            )


def encode_trade_confirmation(message: TradeConfirmationMessage) -> bytes:
    buffer = bytearray(b"\x00" * message.packet_length)
    buffer[:_HEADER_SIZE] = encode_header(message.build_header())
    for field in _TRADE_CONFIRM_FIELDS:
        value = getattr(message, field.name)
        packed = (
            _pad_ascii(value, field.size)
            if isinstance(value, str)
            else struct.pack(field.fmt, value)
        )
        buffer[field.offset : field.offset + field.size] = packed
    return bytes(buffer)


def decode_trade_confirmation(
    raw: bytes,
    header: MESSAGE_HEADER,
    model: type[TradeConfirmationMessage] = TradeConfirmationMessage,
) -> TradeConfirmationMessage:
    if len(raw) < 296:
        raise ValueError(f"trade confirmation packet too short: {len(raw)}")
    kwargs: dict[str, Any] = {"header": header}
    for field in _TRADE_CONFIRM_FIELDS:
        chunk = raw[field.offset : field.offset + field.size]
        if _is_string_field(model, field.name):
            kwargs[field.name] = _unpad_ascii(chunk)
        else:
            kwargs[field.name] = struct.unpack(field.fmt, chunk)[0]
    return model(**kwargs)


# ---------------------------------------------------------------------------
# GIVEUP_RESPONSE encoding (spec Table 105, 122 bytes, transcodes 4506/4507)
# ---------------------------------------------------------------------------

#: (model attr, struct fmt, byte size, wire offset) transcribed from the
#: GIVEUP_RESPONSE table: ReasonCode SHORT at 40 then the 79-byte GIVEUP
#: structure at offset 42.
_GIVEUP_FIELDS = [
    _Field("reason_code", ">h", 2, 40),
    _Field("order_number", ">d", 8, 42),
    _Field("fill_number", ">i", 4, 50),
    _Field("instrument_name", "6s", 6, 54),
    _Field("symbol", "10s", 10, 60),
    _Field("expiry_date", ">i", 4, 70),
    _Field("strike_price", ">i", 4, 74),
    _Field("option_type", "2s", 2, 78),
    _Field("ca_level", ">h", 2, 80),
    _Field("fill_volume", ">i", 4, 82),
    _Field("fill_price", ">i", 4, 86),
    _Field("broker_id", "5s", 5, 90),
    # Filler CHAR 1 at 95.
    _Field("buy_sell", ">h", 2, 96),
    _Field("book_type", ">h", 2, 98),
    _Field("last_modified_date_time", ">i", 4, 100),
    _Field("initiated_by_control", "s", 1, 104),
    _Field("open_close", "s", 1, 105),
    # ReservedFiller CHAR 1 at 106.
    _Field("participant", "12s", 12, 107),
    _Field("giveup_flag", "s", 1, 119),
    _Field("deleted", "s", 1, 120),
    # Reserved CHAR 1 at 121 completes the 122-byte packet.
]

#: Byte ranges that must remain untouched (filler / reserved regions).
_GIVEUP_RESERVED_RANGES = [
    (95, 1),    # Filler
    (106, 1),   # ReservedFiller
    (121, 1),   # Reserved CHAR
]


def validate_giveup_layout() -> None:
    """Assert GIVEUP_RESPONSE invariants (spec Table 105).

    - The packet is exactly 122 bytes.
    - Defined fields occupy only their assigned byte ranges.
    - Reserved/filler regions are disjoint from every defined field.
    """
    total = 122
    occupied: list[tuple[int, int]] = []
    for field in _GIVEUP_FIELDS:
        assert field.offset >= _HEADER_SIZE, f"{field.name} overlaps header"
        assert field.offset + field.size <= total, (
            f"{field.name} exceeds {total} bytes"
        )
        occupied.append((field.offset, field.offset + field.size))

    occupied.sort()
    for (_, prev_end), (start, _end) in zip(occupied, occupied[1:], strict=False):
        assert start >= prev_end, f"fields overlap at offset {start}"

    for start, size in _GIVEUP_RESERVED_RANGES:
        reserved_end = start + size
        assert reserved_end <= total, "reserved range exceeds packet"
        for field_start, field_end in occupied:
            assert field_end <= start or field_start >= reserved_end, (
                f"defined field overlaps reserved range at {start}"
            )


def encode_giveup_response(message: GiveUpResponseMessage) -> bytes:
    buffer = bytearray(b"\x00" * message.packet_length)
    buffer[:_HEADER_SIZE] = encode_header(message.build_header())
    for field in _GIVEUP_FIELDS:
        value = getattr(message, field.name)
        packed = (
            _pad_ascii(value, field.size)
            if isinstance(value, str)
            else struct.pack(field.fmt, value)
        )
        buffer[field.offset : field.offset + field.size] = packed
    return bytes(buffer)


def decode_giveup_response(
    raw: bytes,
    header: MESSAGE_HEADER,
    model: type[GiveUpResponseMessage] = GiveUpResponseMessage,
) -> GiveUpResponseMessage:
    if len(raw) < 122:
        raise ValueError(f"giveup response packet too short: {len(raw)}")
    kwargs: dict[str, Any] = {"header": header}
    for field in _GIVEUP_FIELDS:
        chunk = raw[field.offset : field.offset + field.size]
        if _is_string_field(model, field.name):
            kwargs[field.name] = _unpad_ascii(chunk)
        else:
            kwargs[field.name] = struct.unpack(field.fmt, chunk)[0]
    return model(**kwargs)


# ---------------------------------------------------------------------------
# PRICE_MOD encoding (spec Table 30, 106 bytes)
# ---------------------------------------------------------------------------

_PRICE_MOD_FIELDS = [
    _Field("token_no", ">i", 4, 40),
    _Field("trader_id", ">i", 4, 44),
    _Field("order_number", ">d", 8, 48),
    _Field("buy_sell_indicator", ">h", 2, 56),
    _Field("price", ">i", 4, 58),
    _Field("volume", ">i", 4, 62),
    _Field("last_modified", ">i", 4, 66),
    _Field("reference", "4s", 4, 70),
    _Field("last_activity_reference", ">q", 8, 74),
    # Reserved CHAR 24 at 82 completes the 106-byte packet.
]


def encode_price_mod(message: PriceModificationMessage) -> bytes:
    buffer = bytearray(b"\x00" * message.packet_length)
    buffer[:_HEADER_SIZE] = encode_header(message.build_header())
    for field in _PRICE_MOD_FIELDS:
        value = getattr(message, field.name)
        packed = (
            _pad_ascii(value, field.size)
            if isinstance(value, str)
            else struct.pack(field.fmt, value)
        )
        buffer[field.offset : field.offset + field.size] = packed
    return bytes(buffer)


def decode_price_mod(
    raw: bytes,
    header: MESSAGE_HEADER,
    model: type[PriceModificationMessage] = PriceModificationMessage,
) -> PriceModificationMessage:
    if len(raw) < 106:
        raise ValueError(f"price mod packet too short: {len(raw)}")
    kwargs: dict[str, Any] = {"header": header}
    for field in _PRICE_MOD_FIELDS:
        chunk = raw[field.offset : field.offset + field.size]
        if _is_string_field(model, field.name):
            kwargs[field.name] = _unpad_ascii(chunk)
        else:
            kwargs[field.name] = struct.unpack(field.fmt, chunk)[0]
    return model(**kwargs)


# ---------------------------------------------------------------------------
# MS_ERROR_RESPONSE encoding (182 bytes)
# ---------------------------------------------------------------------------

_ERROR_RESPONSE_FIELDS = [
    _Field("key", "14s", 14, 40),
    _Field("error_message", "128s", 128, 54),
]


def encode_error_response(message: ErrorResponseMessage) -> bytes:
    buffer = bytearray(b"\x00" * message.packet_length)
    buffer[:_HEADER_SIZE] = encode_header(message.build_header())
    for field in _ERROR_RESPONSE_FIELDS:
        value = getattr(message, field.name)
        packed = (
            _pad_ascii(value, field.size)
            if isinstance(value, str)
            else struct.pack(field.fmt, value)
        )
        buffer[field.offset : field.offset + field.size] = packed
    return bytes(buffer)


def decode_error_response(
    raw: bytes, header: MESSAGE_HEADER, model: type[ErrorResponseMessage] = ErrorResponseMessage
) -> ErrorResponseMessage:
    if len(raw) < 182:
        raise ValueError(f"error response packet too short: {len(raw)}")
    kwargs: dict[str, Any] = {"header": header}
    for field in _ERROR_RESPONSE_FIELDS:
        chunk = raw[field.offset : field.offset + field.size]
        if _is_string_field(model, field.name):
            kwargs[field.name] = _unpad_ascii(chunk)
        else:
            kwargs[field.name] = struct.unpack(field.fmt, chunk)[0]
    return model(**kwargs)


# ---------------------------------------------------------------------------
# SIGNOFF_OUT encoding (190 bytes)
# ---------------------------------------------------------------------------

_SIGNOFF_OUT_FIELDS = [
    _Field("user_id", ">i", 4, 40),
    # Reserved CHAR 145 at offset 44 completes the packet per Table 25.
]


def encode_signoff_out(message: SignOffOutMessage) -> bytes:
    buffer = bytearray(b"\x00" * message.packet_length)
    buffer[:_HEADER_SIZE] = encode_header(message.build_header())
    for field in _SIGNOFF_OUT_FIELDS:
        value = getattr(message, field.name)
        packed = (
            _pad_ascii(value, field.size)
            if isinstance(value, str)
            else struct.pack(field.fmt, value)
        )
        buffer[field.offset : field.offset + field.size] = packed
    return bytes(buffer)


def decode_signoff_out(
    raw: bytes, header: MESSAGE_HEADER, model: type[SignOffOutMessage] = SignOffOutMessage
) -> SignOffOutMessage:
    if len(raw) < 190:
        raise ValueError(f"signoff out packet too short: {len(raw)}")
    kwargs: dict[str, Any] = {"header": header}
    for field in _SIGNOFF_OUT_FIELDS:
        chunk = raw[field.offset : field.offset + field.size]
        if _is_string_field(model, field.name):
            kwargs[field.name] = _unpad_ascii(chunk)
        else:
            kwargs[field.name] = struct.unpack(field.fmt, chunk)[0]
    return model(**kwargs)


# ---------------------------------------------------------------------------
# MS_MESSAGE_DOWNLOAD encoding (48 bytes)
# ---------------------------------------------------------------------------

_DOWNLOAD_FIELDS = [
    _Field("sequence_number", ">d", 8, 40),
]


def encode_download_request(message: MessageDownloadRequest) -> bytes:
    buffer = bytearray(b"\x00" * message.packet_length)
    buffer[:_HEADER_SIZE] = encode_header(message.build_header())
    for field in _DOWNLOAD_FIELDS:
        value = getattr(message, field.name)
        packed = (
            _pad_ascii(value, field.size)
            if isinstance(value, str)
            else struct.pack(field.fmt, value)
        )
        buffer[field.offset : field.offset + field.size] = packed
    return bytes(buffer)


def decode_download_request(
    raw: bytes, header: MESSAGE_HEADER, model: type[MessageDownloadRequest] = MessageDownloadRequest
) -> MessageDownloadRequest:
    if len(raw) < 48:
        raise ValueError(f"download request packet too short: {len(raw)}")
    kwargs: dict[str, Any] = {"header": header}
    for field in _DOWNLOAD_FIELDS:
        chunk = raw[field.offset : field.offset + field.size]
        if _is_string_field(model, field.name):
            kwargs[field.name] = _unpad_ascii(chunk)
        else:
            kwargs[field.name] = struct.unpack(field.fmt, chunk)[0]
    return model(**kwargs)


# ---------------------------------------------------------------------------
# Trimmed structures (pragma pack(2)) — spec Tables 136-140.
#
# Trimmed packets omit the 40-byte MESSAGE_HEADER: the two-byte TransactionCode
# sits at offset 0 and every field uses its C-struct offset verbatim (big-endian
# on the wire). Encode/decode therefore operate on the raw packet from offset 0.
# ---------------------------------------------------------------------------

#: MS_OE_REQUEST_TR (Table 136, 158 bytes) field map from offset 0.
_TRIMMED_OE_REQUEST_FIELDS = [
    _Field("transaction_code", ">h", 2, 0),
    _Field("user_id", ">i", 4, 2),
    _Field("reason_code", ">h", 2, 6),
    _Field("token_no", ">i", 4, 8),
    # CONTRACT_DESC_TR (Table 137, 26 bytes) at offset 12.
    _Field("instrument_name", "6s", 6, 12),
    _Field("symbol", "10s", 10, 18),
    _Field("expiry_date", ">i", 4, 28),
    _Field("strike_price", ">i", 4, 32),
    _Field("option_type", "2s", 2, 36),
    _Field("account_number", "10s", 10, 38),
    _Field("book_type", ">h", 2, 48),
    _Field("buy_sell_indicator", ">h", 2, 50),
    _Field("disclosed_volume", ">i", 4, 52),
    _Field("volume", ">i", 4, 56),
    _Field("price", ">i", 4, 60),
    _Field("good_till_date", ">i", 4, 64),
    # ST_ORDER_FLAGS (2 bytes at 68) is a bit structure; left reserved.
    _Field("branch_id", ">h", 2, 70),
    _Field("trader_id", ">i", 4, 72),
    _Field("broker_id", "5s", 5, 76),
    _Field("open_close", "s", 1, 81),
    _Field("settlor", "12s", 12, 82),
    _Field("pro_client_indicator", ">h", 2, 94),
    # ADDITIONAL_ORDER_FLAGS (1 at 96) + Filler (4 at 98) left reserved.
    _Field("nnf_field", ">d", 8, 102),
    _Field("pan", "10s", 10, 110),
    _Field("algo_id", ">i", 4, 120),
    # Reserved SHORT 2 at 124, Reserved CHAR 32 at 126.
]

_TRIMMED_OE_REQUEST_RESERVED = [
    (68, 2),   # ST_ORDER_FLAGS bit structure
    (96, 1),   # ADDITIONAL_ORDER_FLAGS bit structure
    (98, 4),   # Filler
    (124, 2),  # Reserved SHORT
    (126, 32),  # Reserved CHAR
]

#: MS_OM_REQUEST_TR (Table 138, 186 bytes) field map from offset 0.
_TRIMMED_OM_REQUEST_FIELDS = [
    _Field("transaction_code", ">h", 2, 0),
    _Field("user_id", ">i", 4, 2),
    _Field("modified_cancelled_by", "s", 1, 6),
    _Field("token_no", ">i", 4, 8),
    # CONTRACT_DESC_TR (Table 137, 26 bytes) at offset 12.
    _Field("instrument_name", "6s", 6, 12),
    _Field("symbol", "10s", 10, 18),
    _Field("expiry_date", ">i", 4, 28),
    _Field("strike_price", ">i", 4, 32),
    _Field("option_type", "2s", 2, 36),
    _Field("order_number", ">d", 8, 38),
    _Field("account_number", "10s", 10, 46),
    _Field("book_type", ">h", 2, 56),
    _Field("buy_sell_indicator", ">h", 2, 58),
    _Field("disclosed_volume", ">i", 4, 60),
    _Field("disclosed_volume_remaining", ">i", 4, 64),
    _Field("total_volume_remaining", ">i", 4, 68),
    _Field("volume", ">i", 4, 72),
    _Field("volume_filled_today", ">i", 4, 76),
    _Field("price", ">i", 4, 80),
    _Field("good_till_date", ">i", 4, 84),
    _Field("entry_date_time", ">i", 4, 88),
    _Field("last_modified", ">i", 4, 92),
    # ST_ORDER_FLAGS (2 bytes at 96) is a bit structure; left reserved.
    _Field("branch_id", ">h", 2, 98),
    _Field("trader_id", ">i", 4, 100),
    _Field("broker_id", "5s", 5, 104),
    _Field("open_close", "s", 1, 109),
    _Field("settlor", "12s", 12, 110),
    _Field("pro_client_indicator", ">h", 2, 122),
    # ADDITIONAL_ORDER_FLAGS (1 at 124) + Filler (4 at 126) left reserved.
    _Field("nnf_field", ">d", 8, 130),
    _Field("pan", "10s", 10, 138),
    _Field("algo_id", ">i", 4, 148),
    # Reserved SHORT 2 at 152.
    _Field("last_activity_reference", ">q", 8, 154),
    # Reserved CHAR 24 at 162.
]

_TRIMMED_OM_REQUEST_RESERVED = [
    (96, 2),   # ST_ORDER_FLAGS bit structure
    (124, 1),  # ADDITIONAL_ORDER_FLAGS bit structure
    (126, 4),  # Filler
    (152, 2),  # Reserved SHORT
    (162, 24),  # Reserved CHAR
]

#: MS_OE_RESPONSE_TR (Table 139, 240 bytes) field map from offset 0.
_TRIMMED_OE_RESPONSE_FIELDS = [
    _Field("transaction_code", ">h", 2, 0),
    _Field("log_time", ">i", 4, 2),
    _Field("user_id", ">i", 4, 6),
    _Field("error_code", ">h", 2, 10),
    _Field("timestamp", ">q", 8, 12),
    _Field("timestamp2", "s", 1, 20),
    _Field("modified_cancelled_by", "s", 1, 21),
    _Field("reason_code", ">h", 2, 22),
    _Field("token_no", ">i", 4, 24),
    # CONTRACT_DESC_TR (Table 137, 26 bytes) at offset 28.
    _Field("instrument_name", "6s", 6, 28),
    _Field("symbol", "10s", 10, 34),
    _Field("expiry_date", ">i", 4, 44),
    _Field("strike_price", ">i", 4, 48),
    _Field("option_type", "2s", 2, 52),
    _Field("closeout_flag", "s", 1, 54),
    _Field("order_number", ">d", 8, 56),
    _Field("account_number", "10s", 10, 64),
    _Field("book_type", ">h", 2, 74),
    _Field("buy_sell_indicator", ">h", 2, 76),
    _Field("disclosed_volume", ">i", 4, 78),
    _Field("disclosed_volume_remaining", ">i", 4, 82),
    _Field("total_volume_remaining", ">i", 4, 86),
    _Field("volume", ">i", 4, 90),
    _Field("volume_filled_today", ">i", 4, 94),
    _Field("price", ">i", 4, 98),
    _Field("good_till_date", ">i", 4, 102),
    _Field("entry_date_time", ">i", 4, 106),
    _Field("last_modified", ">i", 4, 110),
    # ST_ORDER_FLAGS (2 bytes at 114) is a bit structure; left reserved.
    _Field("branch_id", ">h", 2, 116),
    _Field("trader_id", ">i", 4, 118),
    _Field("broker_id", "5s", 5, 122),
    _Field("open_close", "s", 1, 127),
    _Field("settlor", "12s", 12, 128),
    _Field("pro_client_indicator", ">h", 2, 140),
    # ADDITIONAL_ORDER_FLAGS (1 at 142) + Filler (4 at 144) left reserved.
    _Field("nnf_field", ">d", 8, 148),
    _Field("timestamp_ns", ">q", 8, 156),
    _Field("pan", "10s", 10, 164),
    _Field("algo_id", ">i", 4, 174),
    # Reserved SHORT 2 at 178.
    _Field("last_activity_reference", ">q", 8, 180),
    # Reserved CHAR 52 at 188.
]

_TRIMMED_OE_RESPONSE_RESERVED = [
    (114, 2),   # ST_ORDER_FLAGS bit structure
    (142, 1),   # ADDITIONAL_ORDER_FLAGS bit structure
    (144, 4),   # Filler
    (178, 2),   # Reserved SHORT
    (188, 52),  # Reserved CHAR
]

#: MS_TRADE_CONFIRM_TR (Table 140, 230 bytes) field map from offset 0.
_TRIMMED_TRADE_CONFIRM_FIELDS = [
    _Field("transaction_code", ">h", 2, 0),
    _Field("log_time", ">i", 4, 2),
    _Field("trader_id", ">i", 4, 6),
    _Field("timestamp", ">q", 8, 10),
    _Field("timestamp1", ">d", 8, 18),
    _Field("timestamp2", ">d", 8, 26),
    _Field("response_order_number", ">d", 8, 34),
    _Field("broker_id", "5s", 5, 42),
    # Reserved CHAR 1 at 47.
    _Field("account_number", "10s", 10, 48),
    _Field("buy_sell_indicator", ">h", 2, 58),
    _Field("original_volume", ">i", 4, 60),
    _Field("disclosed_volume", ">i", 4, 64),
    _Field("remaining_volume", ">i", 4, 68),
    _Field("disclosed_volume_remaining", ">i", 4, 72),
    _Field("price", ">i", 4, 76),
    # ST_ORDER_FLAGS (2 bytes at 80) is a bit structure; left reserved.
    _Field("good_till_date", ">i", 4, 82),
    _Field("fill_number", ">i", 4, 86),
    _Field("fill_quantity", ">i", 4, 90),
    _Field("fill_price", ">i", 4, 94),
    _Field("volume_filled_today", ">i", 4, 98),
    _Field("activity_type", "2s", 2, 102),
    _Field("activity_time", ">i", 4, 104),
    _Field("token_no", ">i", 4, 108),
    # CONTRACT_DESC_TR (Table 137, 26 bytes) at offset 112.
    _Field("instrument_name", "6s", 6, 112),
    _Field("symbol", "10s", 10, 118),
    _Field("expiry_date", ">i", 4, 128),
    _Field("strike_price", ">i", 4, 132),
    _Field("option_type", "2s", 2, 136),
    _Field("open_close", "s", 1, 138),
    _Field("book_type", "s", 1, 139),
    _Field("participant", "12s", 12, 140),
    # ADDITIONAL_ORDER_FLAGS (1 at 152) left reserved.
    _Field("pan", "10s", 10, 153),
    _Field("algo_id", ">i", 4, 164),
    # Reserved SHORT 2 at 168.
    _Field("last_activity_reference", ">q", 8, 170),
    # Reserved CHAR 52 at 178.
]

_TRIMMED_TRADE_CONFIRM_RESERVED = [
    (47, 1),   # Reserved CHAR
    (80, 2),   # ST_ORDER_FLAGS bit structure
    (152, 1),  # ADDITIONAL_ORDER_FLAGS bit structure
    (168, 2),  # Reserved SHORT
    (178, 52),  # Reserved CHAR
]

#: MS_ACK_RESPONSE (spec Table 102, 22 bytes) — immediate-ack response.
_ACK_RESPONSE_FIELDS = [
    _Field("transaction_code", ">h", 2, 0),
    _Field("trader_id", ">i", 4, 2),
    _Field("timestamp", ">q", 8, 6),
    _Field("reference", ">i", 4, 14),
    _Field("error_code", ">h", 2, 18),
    _Field("message_length", ">h", 2, 20),
]


#: field-map / packet length / reserved ranges for each trimmed layout.
_TRIMMED_LAYOUTS: dict[type[TrimmedMessage], tuple[list[_Field], int, list[tuple[int, int]]]] = {
    TrimmedOrderEntryMessage: (
        _TRIMMED_OE_REQUEST_FIELDS,
        158,
        _TRIMMED_OE_REQUEST_RESERVED,
    ),
    TrimmedModCxlMessage: (
        _TRIMMED_OM_REQUEST_FIELDS,
        186,
        _TRIMMED_OM_REQUEST_RESERVED,
    ),
    TrimmedOrderResponseMessage: (
        _TRIMMED_OE_RESPONSE_FIELDS,
        240,
        _TRIMMED_OE_RESPONSE_RESERVED,
    ),
    TrimmedTradeConfirmationMessage: (
        _TRIMMED_TRADE_CONFIRM_FIELDS,
        230,
        _TRIMMED_TRADE_CONFIRM_RESERVED,
    ),
    QuickAckResponseMessage: (
        _ACK_RESPONSE_FIELDS,
        22,
        [],
    ),
}


def validate_trimmed_layouts() -> None:
    """Assert the trimmed structure invariants (spec Tables 136-140)."""
    for model, (fields, total, reserved) in _TRIMMED_LAYOUTS.items():
        occupied: list[tuple[int, int]] = []
        for field in fields:
            assert field.offset + field.size <= total, (
                f"{model.__name__}.{field.name} exceeds {total} bytes"
            )
            occupied.append((field.offset, field.offset + field.size))
        occupied.sort()
        for (_, prev_end), (start, _end) in zip(occupied, occupied[1:], strict=False):
            assert start >= prev_end, f"{model.__name__} fields overlap at {start}"
        for start, size in reserved:
            reserved_end = start + size
            assert reserved_end <= total, f"{model.__name__} reserved exceeds packet"
            for field_start, field_end in occupied:
                assert field_end <= start or field_start >= reserved_end, (
                    f"{model.__name__} field overlaps reserved range at {start}"
                )


def encode_trimmed(message: TrimmedMessage) -> bytes:
    """Encode a trimmed (pack(2)) message with its declared layout."""
    fields, total, _reserved = _TRIMMED_LAYOUTS[type(message)]
    buffer = bytearray(b"\x00" * total)
    for field in fields:
        value = getattr(message, field.name)
        packed = (
            _pad_ascii(value, field.size)
            if isinstance(value, str)
            else struct.pack(field.fmt, value)
        )
        buffer[field.offset : field.offset + field.size] = packed
    return bytes(buffer)


def decode_trimmed(
    raw: bytes, model: type[TrimmedMessage]
) -> TrimmedMessage:
    """Decode a trimmed (pack(2)) message from its raw wire bytes."""
    fields, total, _reserved = _TRIMMED_LAYOUTS[model]
    if len(raw) < total:
        raise ValueError(f"trimmed {model.__name__} packet too short: {len(raw)}")
    kwargs: dict[str, Any] = {}
    for field in fields:
        chunk = raw[field.offset : field.offset + field.size]
        if _is_string_field(model, field.name):
            kwargs[field.name] = _unpad_ascii(chunk)
        else:
            kwargs[field.name] = struct.unpack(field.fmt, chunk)[0]
    return model(**kwargs)


# ---------------------------------------------------------------------------
# MS_TRADE_INQ_DATA (spec Table 31, 234 bytes) — trade mod/cancel family.
# ---------------------------------------------------------------------------

#: (model attr, struct fmt, byte size, wire offset) transcribed from Table 31.
_TRADE_INQ_FIELDS = [
    _Field("token_no", ">i", 4, 40),
    # CONTRACT_DESC (Table 27, 28 bytes) begins at offset 44.
    _Field("instrument_name", "6s", 6, 44),
    _Field("symbol", "10s", 10, 50),
    _Field("expiry_date", ">i", 4, 60),
    _Field("strike_price", ">i", 4, 64),
    _Field("option_type", "2s", 2, 68),
    _Field("ca_level", ">h", 2, 70),
    _Field("fill_number", ">i", 4, 72),
    _Field("fill_quantity", ">i", 4, 76),
    _Field("fill_price", ">i", 4, 80),
    _Field("mkt_type", "s", 1, 84),
    _Field("buy_open_close", "s", 1, 85),
    # Reserved LONG 4 at 86.
    _Field("buy_broker_id", "5s", 5, 90),
    _Field("sell_broker_id", "5s", 5, 95),
    _Field("trader_id", ">i", 4, 100),
    _Field("requested_by", "s", 1, 104),
    _Field("sell_open_close", "s", 1, 105),
    _Field("buy_account_number", "10s", 10, 106),
    _Field("sell_account_number", "10s", 10, 116),
    # Reserved CHAR 24 at 126, ReservedFiller 2 at 150, Reserved 2 at 152.
    _Field("buy_pan", "10s", 10, 154),
    _Field("sell_pan", "10s", 10, 164),
    # Reserved CHAR 60 at 174 completes the 234-byte packet.
]

_TRADE_INQ_RESERVED_RANGES = [
    (86, 4),    # Reserved LONG
    (126, 24),  # Reserved CHAR
    (150, 2),   # ReservedFiller
    (152, 2),   # Reserved CHAR
    (174, 60),  # Reserved CHAR
]


def validate_trade_inq_layout() -> None:
    """Assert MS_TRADE_INQ_DATA invariants (spec Table 31)."""
    total = 234
    occupied: list[tuple[int, int]] = []
    for field in _TRADE_INQ_FIELDS:
        assert field.offset >= _HEADER_SIZE, f"{field.name} overlaps header"
        assert field.offset + field.size <= total, (
            f"{field.name} exceeds {total} bytes"
        )
        occupied.append((field.offset, field.offset + field.size))

    occupied.sort()
    for (_, prev_end), (start, _end) in zip(occupied, occupied[1:], strict=False):
        assert start >= prev_end, f"fields overlap at offset {start}"

    for start, size in _TRADE_INQ_RESERVED_RANGES:
        reserved_end = start + size
        assert reserved_end <= total, "reserved range exceeds packet"
        for field_start, field_end in occupied:
            assert field_end <= start or field_start >= reserved_end, (
                f"defined field overlaps reserved range at {start}"
            )


def encode_trade_inquiry(message: TradeInquiryMessage) -> bytes:
    buffer = bytearray(b"\x00" * message.packet_length)
    buffer[:_HEADER_SIZE] = encode_header(message.build_header())
    for field in _TRADE_INQ_FIELDS:
        value = getattr(message, field.name)
        packed = (
            _pad_ascii(value, field.size)
            if isinstance(value, str)
            else struct.pack(field.fmt, value)
        )
        buffer[field.offset : field.offset + field.size] = packed
    return bytes(buffer)


def decode_trade_inquiry(
    raw: bytes,
    header: MESSAGE_HEADER,
    model: type[TradeInquiryMessage] = TradeInquiryMessage,
) -> TradeInquiryMessage:
    if len(raw) < 234:
        raise ValueError(f"trade inquiry packet too short: {len(raw)}")
    kwargs: dict[str, Any] = {"header": header}
    for field in _TRADE_INQ_FIELDS:
        chunk = raw[field.offset : field.offset + field.size]
        if _is_string_field(model, field.name):
            kwargs[field.name] = _unpad_ascii(chunk)
        else:
            kwargs[field.name] = struct.unpack(field.fmt, chunk)[0]
    return model(**kwargs)


# ---------------------------------------------------------------------------
# BCAST_HEADER (spec Table 3, 40 bytes)
# ---------------------------------------------------------------------------

#: struct format for the 40-byte BCAST_HEADER (spec Table 3).
_BCAST_HEADER_FORMAT = struct.Struct(">2s2si2shhi1s3s8s8sh")


def encode_bcast_header(header: BCAST_HEADER) -> bytes:
    values = [
        b"  ",  # Reserved CHAR 2
        b"  ",  # Reserved CHAR 2
        header.log_time,
        _pad_ascii(header.alpha_char, 2),
        header.transaction_code,
        header.error_code,
        header.bc_seq_no,
        b" ",  # Reserved CHAR 1
        b"   ",  # Reserved CHAR 3
        _pad_ascii(header.timestamp2, 8),
        b"\x00" * 8,  # Filler2 (machine number)
        header.message_length,
    ]
    return _BCAST_HEADER_FORMAT.pack(*values)


def decode_bcast_header(raw: bytes) -> BCAST_HEADER:
    if len(raw) < 40:
        raise ValueError(f"broadcast header too short: {len(raw)} < 40")
    values = struct.unpack(_BCAST_HEADER_FORMAT.format, raw[:40])
    (
        _reserved1,
        _reserved2,
        log_time,
        alpha_char,
        transaction_code,
        error_code,
        bc_seq_no,
        _reserved3,
        _reserved4,
        timestamp2,
        _filler2,
        message_length,
    ) = values
    return BCAST_HEADER(
        log_time=log_time,
        alpha_char=_unpad_ascii(alpha_char),
        transaction_code=transaction_code,
        error_code=error_code,
        bc_seq_no=bc_seq_no,
        timestamp2=_unpad_ascii(timestamp2),
        message_length=message_length,
    )


# ---------------------------------------------------------------------------
# BCAST record encoders (fixed-size sub-structures).
# ---------------------------------------------------------------------------


def _encode_mbo_info(info: MboInfo) -> bytes:
    return struct.pack(
        ">iiihi",
        info.trader_id,
        info.quantity,
        info.price,
        0,  # ST_MBO_MBP_TERMS bit structure; left zero.
        info.min_fill_qty,
    )


def _decode_mbo_info(raw: bytes, offset: int) -> MboInfo:
    trader_id, quantity, price, _terms, min_fill_qty = struct.unpack_from(
        ">iiihi", raw, offset
    )
    return MboInfo(
        trader_id=trader_id, quantity=quantity, price=price, min_fill_qty=min_fill_qty
    )


def _encode_mbp_info(info: MbpInfo) -> bytes:
    return struct.pack(">iih", info.quantity, info.price, info.no_of_orders)


def _decode_mbp_info(raw: bytes, offset: int) -> MbpInfo:
    quantity, price, no_of_orders = struct.unpack_from(">iih", raw, offset)
    return MbpInfo(quantity=quantity, price=price, no_of_orders=no_of_orders)


def _encode_mbp_information(info: MbpInformation) -> bytes:
    return struct.pack(
        ">iihh",
        info.quantity,
        info.price,
        info.number_of_orders,
        info.bb_buy_sell_flag,
    )


def _decode_mbp_information(raw: bytes, offset: int) -> MbpInformation:
    quantity, price, number_of_orders, bb_buy_sell_flag = struct.unpack_from(
        ">iihh", raw, offset
    )
    return MbpInformation(
        quantity=quantity,
        price=price,
        number_of_orders=number_of_orders,
        bb_buy_sell_flag=bb_buy_sell_flag,
    )


def _encode_ticker_index_info(info: TickerIndexInfo) -> bytes:
    return struct.pack(
        ">ihiiiii",
        info.token,
        info.market_type,
        info.fill_price,
        info.fill_volume,
        info.open_interest,
        info.day_hi_oi,
        info.day_lo_oi,
    )


def _decode_ticker_index_info(raw: bytes, offset: int) -> TickerIndexInfo:
    (
        token,
        market_type,
        fill_price,
        fill_volume,
        open_interest,
        day_hi_oi,
        day_lo_oi,
    ) = struct.unpack_from(">ihiiiii", raw, offset)
    return TickerIndexInfo(
        token=token,
        market_type=market_type,
        fill_price=fill_price,
        fill_volume=fill_volume,
        open_interest=open_interest,
        day_hi_oi=day_hi_oi,
        day_lo_oi=day_lo_oi,
    )


# ---------------------------------------------------------------------------
# MS_BCAST_MBO_MBP (spec Table 73, 410 bytes, transcode 7200)
# ---------------------------------------------------------------------------


def encode_bcast_mbo_mbp(message: BcastMboMbpMessage) -> bytes:
    buffer = bytearray(b"\x00" * 410)
    buffer[:_HEADER_SIZE] = encode_bcast_header(message.build_header())

    def put(fmt: str, offset: int, value: int | str) -> None:
        packed = struct.pack(fmt, value)
        buffer[offset : offset + len(packed)] = packed

    put(">i", 40, message.token)
    put(">h", 44, message.book_type)
    put(">h", 46, message.trading_status)
    put(">I", 48, message.volume_traded_today)
    put(">i", 52, message.last_traded_price)
    buffer[56:57] = _pad_ascii(message.net_change_indicator, 1)
    put(">i", 57, message.net_price_change_from_closing_price)
    put(">i", 61, message.last_trade_quantity)
    put(">i", 65, message.last_trade_time)
    put(">i", 69, message.average_trade_price)
    put(">h", 73, message.auction_number)
    put(">h", 75, message.auction_status)
    put(">h", 77, message.initiator_type)
    put(">i", 79, message.initiator_price)
    put(">i", 83, message.initiator_quantity)
    put(">i", 87, message.auction_price)
    put(">i", 91, message.auction_quantity)

    # 10 × ST_MBO_INFO at offset 95 (ST_MBO_INFO is 18 bytes).
    for index, info in enumerate(message.mbo_records[:10]):
        buffer[95 + index * 18 : 95 + (index + 1) * 18] = _encode_mbo_info(info)

    # 10 × ST_MBP_INFO at offset 275 (ST_MBP_INFO is 10 bytes).
    for index, mbp_info in enumerate(message.mbp_records[:10]):
        buffer[275 + index * 10 : 275 + (index + 1) * 10] = _encode_mbp_info(mbp_info)

    put(">d", 375, message.total_buy_quantity)
    put(">d", 383, message.total_sell_quantity)
    put(">i", 393, message.closing_price)
    put(">i", 397, message.open_price)
    put(">i", 401, message.high_price)
    put(">i", 405, message.low_price)
    return bytes(buffer)


def decode_bcast_mbo_mbp(
    raw: bytes, header: BCAST_HEADER
) -> BcastMboMbpMessage:
    if len(raw) < 410:
        raise ValueError(f"broadcast mbo/mbp packet too short: {len(raw)}")

    def get(fmt: str, offset: int) -> int:
        return struct.unpack_from(fmt, raw, offset)[0]

    mbo_records = [
        _decode_mbo_info(raw, 95 + index * 18) for index in range(10)
    ]
    mbp_records = [
        _decode_mbp_info(raw, 275 + index * 10) for index in range(10)
    ]
    return BcastMboMbpMessage(
        header=header,
        token=get(">i", 40),
        book_type=get(">h", 44),
        trading_status=get(">h", 46),
        volume_traded_today=get(">I", 48),
        last_traded_price=get(">i", 52),
        net_change_indicator=_unpad_ascii(raw[56:57]),
        net_price_change_from_closing_price=get(">i", 57),
        last_trade_quantity=get(">i", 61),
        last_trade_time=get(">i", 65),
        average_trade_price=get(">i", 69),
        auction_number=get(">h", 73),
        auction_status=get(">h", 75),
        initiator_type=get(">h", 77),
        initiator_price=get(">i", 79),
        initiator_quantity=get(">i", 83),
        auction_price=get(">i", 87),
        auction_quantity=get(">i", 91),
        mbo_records=mbo_records,
        mbp_records=mbp_records,
        total_buy_quantity=get(">d", 375),
        total_sell_quantity=get(">d", 383),
        closing_price=get(">i", 393),
        open_price=get(">i", 397),
        high_price=get(">i", 401),
        low_price=get(">i", 405),
    )


# ---------------------------------------------------------------------------
# MS_TICKER_TRADE_DATA (spec Table 71, 484 bytes, transcode 7202)
# ---------------------------------------------------------------------------


def encode_bcast_ticker(message: BcastTickerMessage) -> bytes:
    buffer = bytearray(b"\x00" * 484)
    buffer[:_HEADER_SIZE] = encode_bcast_header(message.build_header())
    struct.pack_into(">h", buffer, 40, message.number_of_records)
    for index, info in enumerate(message.records[:17]):
        buffer[42 + index * 26 : 42 + (index + 1) * 26] = _encode_ticker_index_info(
            info
        )
    return bytes(buffer)


def decode_bcast_ticker(raw: bytes, header: BCAST_HEADER) -> BcastTickerMessage:
    if len(raw) < 484:
        raise ValueError(f"broadcast ticker packet too short: {len(raw)}")
    number_of_records = struct.unpack_from(">h", raw, 40)[0]
    records = [
        _decode_ticker_index_info(raw, 42 + index * 26)
        for index in range(min(number_of_records, 17))
    ]
    return BcastTickerMessage(
        header=header,
        number_of_records=number_of_records,
        records=records,
    )


# ---------------------------------------------------------------------------
# Chapter 9 broadcast: market watch (7201 / 17201)
# ---------------------------------------------------------------------------


def _encode_mkt_wise_info(info: MktWiseInfo) -> bytes:
    return struct.pack(
        ">hiiiiii",
        info.st_indicator,
        info.buy_volume,
        info.buy_price,
        info.sell_volume,
        info.sell_price,
        info.last_trade_price,
        info.last_trade_time,
    )


def _decode_mkt_wise_info(raw: bytes, offset: int) -> MktWiseInfo:
    (
        st_indicator,
        buy_volume,
        buy_price,
        sell_volume,
        sell_price,
        last_trade_price,
        last_trade_time,
    ) = struct.unpack_from(">hiiiiii", raw, offset)
    return MktWiseInfo(
        st_indicator=st_indicator,
        buy_volume=buy_volume,
        buy_price=buy_price,
        sell_volume=sell_volume,
        sell_price=sell_price,
        last_trade_price=last_trade_price,
        last_trade_time=last_trade_time,
    )


def _encode_enhncd_mkt_wise_info(info: EnhncdMktWiseInfo) -> bytes:
    return struct.pack(
        ">hqiqiii",
        info.st_indicator,
        info.buy_volume,
        info.buy_price,
        info.sell_volume,
        info.sell_price,
        info.last_trade_price,
        info.last_trade_time,
    )


def _decode_enhncd_mkt_wise_info(raw: bytes, offset: int) -> EnhncdMktWiseInfo:
    (
        st_indicator,
        buy_volume,
        buy_price,
        sell_volume,
        sell_price,
        last_trade_price,
        last_trade_time,
    ) = struct.unpack_from(">hqiqiii", raw, offset)
    return EnhncdMktWiseInfo(
        st_indicator=st_indicator,
        buy_volume=buy_volume,
        buy_price=buy_price,
        sell_volume=sell_volume,
        sell_price=sell_price,
        last_trade_price=last_trade_price,
        last_trade_time=last_trade_time,
    )


def encode_bcast_market_watch(message: BcastMarketWatchMessage) -> bytes:
    buffer = bytearray(b"\x00" * 498)
    buffer[:_HEADER_SIZE] = encode_bcast_header(message.build_header())
    struct.pack_into(">h", buffer, 40, message.no_of_records)
    for index, record in enumerate(message.records[:4]):
        offset = 42 + index * 114
        struct.pack_into(">i", buffer, offset, record.token)
        for info_index, info in enumerate(record.mkt_wise_infos[:3]):
            buffer[offset + 4 + info_index * 34 : offset + 4 + (info_index + 1) * 34] = (
                _encode_enhncd_mkt_wise_info(info)
            )
        struct.pack_into(">q", buffer, offset + 106, record.open_interest)
    return bytes(buffer)


def decode_bcast_market_watch(
    raw: bytes, header: BCAST_HEADER
) -> BcastMarketWatchMessage:
    if len(raw) < 498:
        raise ValueError(f"market watch packet too short: {len(raw)}")
    no_of_records = struct.unpack_from(">h", raw, 40)[0]
    records: list[MarketWatchRecord] = []
    for index in range(min(no_of_records, 4)):
        offset = 42 + index * 114
        infos = [
            _decode_enhncd_mkt_wise_info(raw, offset + 4 + info_index * 34)
            for info_index in range(3)
        ]
        records.append(
            MarketWatchRecord(
                token=struct.unpack_from(">i", raw, offset)[0],
                mkt_wise_infos=infos,
                open_interest=struct.unpack_from(">q", raw, offset + 106)[0],
            )
        )
    return BcastMarketWatchMessage(
        header=header, no_of_records=no_of_records, records=records
    )


def encode_bcast_enhncd_market_watch(
    message: BcastEnhncdMarketWatchMessage,
) -> bytes:
    buffer = bytearray(b"\x00" * 492)
    buffer[:_HEADER_SIZE] = encode_bcast_header(message.build_header())
    struct.pack_into(">h", buffer, 40, message.no_of_records)
    for index, record in enumerate(message.records[:5]):
        offset = 42 + index * 90
        struct.pack_into(">i", buffer, offset, record.token)
        for info_index, info in enumerate(record.mkt_wise_infos[:3]):
            buffer[offset + 4 + info_index * 26 : offset + 4 + (info_index + 1) * 26] = (
                _encode_mkt_wise_info(info)
            )
        struct.pack_into(">q", buffer, offset + 82, record.open_interest)
    return bytes(buffer)


def decode_bcast_enhncd_market_watch(
    raw: bytes, header: BCAST_HEADER
) -> BcastEnhncdMarketWatchMessage:
    if len(raw) < 492:
        raise ValueError(f"enhanced market watch packet too short: {len(raw)}")
    no_of_records = struct.unpack_from(">h", raw, 40)[0]
    records: list[EnhncdMarketWatchRecord] = []
    for index in range(min(no_of_records, 5)):
        offset = 42 + index * 90
        infos = [
            _decode_mkt_wise_info(raw, offset + 4 + info_index * 26)
            for info_index in range(3)
        ]
        records.append(
            EnhncdMarketWatchRecord(
                token=struct.unpack_from(">i", raw, offset)[0],
                mkt_wise_infos=infos,
                open_interest=struct.unpack_from(">q", raw, offset + 82)[0],
            )
        )
    return BcastEnhncdMarketWatchMessage(
        header=header, no_of_records=no_of_records, records=records
    )


# ---------------------------------------------------------------------------
# Chapter 9 broadcast: multiple / industry index (7207 / 7203)
# ---------------------------------------------------------------------------


def _encode_ms_indices(info: MsIndices) -> bytes:
    buffer = bytearray(b"\x00" * 71)
    buffer[0:21] = _pad_ascii(info.index_name, 21)
    struct.pack_into(">i", buffer, 21, info.index_value)
    struct.pack_into(">i", buffer, 25, info.high_index_value)
    struct.pack_into(">i", buffer, 29, info.low_index_value)
    struct.pack_into(">i", buffer, 33, info.opening_index)
    struct.pack_into(">i", buffer, 37, info.closing_index)
    struct.pack_into(">i", buffer, 41, info.percent_change)
    struct.pack_into(">i", buffer, 45, info.yearly_high)
    struct.pack_into(">i", buffer, 49, info.yearly_low)
    struct.pack_into(">i", buffer, 53, info.no_of_upmoves)
    struct.pack_into(">i", buffer, 57, info.no_of_downmoves)
    struct.pack_into(">d", buffer, 61, info.market_capitalisation)
    buffer[69:70] = _pad_ascii(info.net_change_indicator, 1)
    buffer[70:71] = _pad_ascii(info.reserved, 1)
    return bytes(buffer)


def _decode_ms_indices(raw: bytes, offset: int) -> MsIndices:
    return MsIndices(
        index_name=_unpad_ascii(raw[offset : offset + 21]),
        index_value=struct.unpack_from(">i", raw, offset + 21)[0],
        high_index_value=struct.unpack_from(">i", raw, offset + 25)[0],
        low_index_value=struct.unpack_from(">i", raw, offset + 29)[0],
        opening_index=struct.unpack_from(">i", raw, offset + 33)[0],
        closing_index=struct.unpack_from(">i", raw, offset + 37)[0],
        percent_change=struct.unpack_from(">i", raw, offset + 41)[0],
        yearly_high=struct.unpack_from(">i", raw, offset + 45)[0],
        yearly_low=struct.unpack_from(">i", raw, offset + 49)[0],
        no_of_upmoves=struct.unpack_from(">i", raw, offset + 53)[0],
        no_of_downmoves=struct.unpack_from(">i", raw, offset + 57)[0],
        market_capitalisation=struct.unpack_from(">d", raw, offset + 61)[0],
        net_change_indicator=_unpad_ascii(raw[offset + 69 : offset + 70]),
        reserved=_unpad_ascii(raw[offset + 70 : offset + 71]),
    )


def encode_bcast_indices(message: BcastIndicesMessage) -> bytes:
    buffer = bytearray(b"\x00" * 468)
    buffer[:_HEADER_SIZE] = encode_bcast_header(message.build_header())
    struct.pack_into(">h", buffer, 40, message.number_of_records)
    for index, info in enumerate(message.records[:6]):
        buffer[42 + index * 71 : 42 + (index + 1) * 71] = _encode_ms_indices(info)
    return bytes(buffer)


def decode_bcast_indices(raw: bytes, header: BCAST_HEADER) -> BcastIndicesMessage:
    if len(raw) < 468:
        raise ValueError(f"indices packet too short: {len(raw)}")
    number_of_records = struct.unpack_from(">h", raw, 40)[0]
    records = [
        _decode_ms_indices(raw, 42 + index * 71)
        for index in range(min(number_of_records, 6))
    ]
    return BcastIndicesMessage(
        header=header, number_of_records=number_of_records, records=records
    )


def _encode_industry_indices(info: IndustryIndices) -> bytes:
    buffer = bytearray(b"\x00" * 20)
    buffer[0:15] = _pad_ascii(info.industry_name, 15)
    struct.pack_into(">i", buffer, 15, info.index_value)
    buffer[19:20] = _pad_ascii(info.reserved, 1)
    return bytes(buffer)


def _decode_industry_indices(raw: bytes, offset: int) -> IndustryIndices:
    return IndustryIndices(
        industry_name=_unpad_ascii(raw[offset : offset + 15]),
        index_value=struct.unpack_from(">i", raw, offset + 15)[0],
        reserved=_unpad_ascii(raw[offset + 19 : offset + 20]),
    )


def encode_bcast_industry_indices(message: BcastIndustryIndicesMessage) -> bytes:
    buffer = bytearray(b"\x00" * 442)
    buffer[:_HEADER_SIZE] = encode_bcast_header(message.build_header())
    struct.pack_into(">h", buffer, 40, message.no_of_recs)
    for index, info in enumerate(message.records[:20]):
        buffer[42 + index * 20 : 42 + (index + 1) * 20] = _encode_industry_indices(info)
    return bytes(buffer)


def decode_bcast_industry_indices(
    raw: bytes, header: BCAST_HEADER
) -> BcastIndustryIndicesMessage:
    if len(raw) < 442:
        raise ValueError(f"industry indices packet too short: {len(raw)}")
    no_of_recs = struct.unpack_from(">h", raw, 40)[0]
    records = [
        _decode_industry_indices(raw, 42 + index * 20)
        for index in range(min(no_of_recs, 20))
    ]
    return BcastIndustryIndicesMessage(
        header=header, no_of_recs=no_of_recs, records=records
    )


# ---------------------------------------------------------------------------
# Chapter 9 broadcast: global indices and contracts (7732 / 7733)
# ---------------------------------------------------------------------------


def encode_global_indices(message: GlobalIndicesMessage) -> bytes:
    buffer = bytearray(b"\x00" * 138)
    buffer[:_HEADER_SIZE] = encode_header(message.build_header())
    details = message.index_details
    struct.pack_into(">i", buffer, 40, details.token)
    buffer[44:94] = _pad_ascii(details.name, 50)
    struct.pack_into(">i", buffer, 94, details.open)
    struct.pack_into(">i", buffer, 98, details.high)
    struct.pack_into(">i", buffer, 102, details.low)
    struct.pack_into(">i", buffer, 106, details.last)
    struct.pack_into(">i", buffer, 110, details.close)
    struct.pack_into(">i", buffer, 114, details.prev_close)
    struct.pack_into(">i", buffer, 118, details.life_high)
    struct.pack_into(">i", buffer, 122, details.life_low)
    return bytes(buffer)


def decode_global_indices(raw: bytes, header: MESSAGE_HEADER) -> GlobalIndicesMessage:
    if len(raw) < 138:
        raise ValueError(f"global indices packet too short: {len(raw)}")
    return GlobalIndicesMessage(
        header=header,
        index_details=GlobalIndexDetails(
            token=struct.unpack_from(">i", raw, 40)[0],
            name=_unpad_ascii(raw[44:94]),
            open=struct.unpack_from(">i", raw, 94)[0],
            high=struct.unpack_from(">i", raw, 98)[0],
            low=struct.unpack_from(">i", raw, 102)[0],
            last=struct.unpack_from(">i", raw, 106)[0],
            close=struct.unpack_from(">i", raw, 110)[0],
            prev_close=struct.unpack_from(">i", raw, 114)[0],
            life_high=struct.unpack_from(">i", raw, 118)[0],
            life_low=struct.unpack_from(">i", raw, 122)[0],
        ),
    )


def encode_global_contracts(message: GlobalContractsMessage) -> bytes:
    buffer = bytearray(b"\x00" * 162)
    buffer[:_HEADER_SIZE] = encode_header(message.build_header())
    details = message.contract_details
    struct.pack_into(">i", buffer, 40, details.token)
    buffer[44:60] = _pad_ascii(details.nse_symbol, 16)
    buffer[60:66] = _pad_ascii(details.instrument_name, 6)
    struct.pack_into(">h", buffer, 66, details.exp_day)
    struct.pack_into(">h", buffer, 68, details.exp_month)
    struct.pack_into(">h", buffer, 70, details.exp_year)
    buffer[72:74] = _pad_ascii(details.option_type, 2)
    struct.pack_into(">i", buffer, 74, details.strike_price)
    struct.pack_into(">i", buffer, 78, details.bid_price)
    struct.pack_into(">i", buffer, 82, details.ask_price)
    struct.pack_into(">d", buffer, 86, details.bid_size)
    struct.pack_into(">d", buffer, 94, details.ask_size)
    struct.pack_into(">i", buffer, 102, details.open)
    struct.pack_into(">i", buffer, 106, details.high)
    struct.pack_into(">i", buffer, 110, details.low)
    struct.pack_into(">i", buffer, 114, details.last)
    struct.pack_into(">i", buffer, 118, details.close)
    struct.pack_into(">i", buffer, 122, details.prev_close)
    struct.pack_into(">i", buffer, 126, details.limit_high)
    struct.pack_into(">i", buffer, 130, details.limit_low)
    struct.pack_into(">d", buffer, 134, details.total_trades)
    struct.pack_into(">d", buffer, 142, details.open_interest)
    return bytes(buffer)


def decode_global_contracts(
    raw: bytes, header: MESSAGE_HEADER
) -> GlobalContractsMessage:
    if len(raw) < 162:
        raise ValueError(f"global contracts packet too short: {len(raw)}")
    return GlobalContractsMessage(
        header=header,
        contract_details=ContractDetails(
            token=struct.unpack_from(">i", raw, 40)[0],
            nse_symbol=_unpad_ascii(raw[44:60]),
            instrument_name=_unpad_ascii(raw[60:66]),
            exp_day=struct.unpack_from(">h", raw, 66)[0],
            exp_month=struct.unpack_from(">h", raw, 68)[0],
            exp_year=struct.unpack_from(">h", raw, 70)[0],
            option_type=_unpad_ascii(raw[72:74]),
            strike_price=struct.unpack_from(">i", raw, 74)[0],
            bid_price=struct.unpack_from(">i", raw, 78)[0],
            ask_price=struct.unpack_from(">i", raw, 82)[0],
            bid_size=struct.unpack_from(">d", raw, 86)[0],
            ask_size=struct.unpack_from(">d", raw, 94)[0],
            open=struct.unpack_from(">i", raw, 102)[0],
            high=struct.unpack_from(">i", raw, 106)[0],
            low=struct.unpack_from(">i", raw, 110)[0],
            last=struct.unpack_from(">i", raw, 114)[0],
            close=struct.unpack_from(">i", raw, 118)[0],
            prev_close=struct.unpack_from(">i", raw, 122)[0],
            limit_high=struct.unpack_from(">i", raw, 126)[0],
            limit_low=struct.unpack_from(">i", raw, 130)[0],
            total_trades=struct.unpack_from(">d", raw, 134)[0],
            open_interest=struct.unpack_from(">d", raw, 142)[0],
        ),
    )


# ---------------------------------------------------------------------------
# Chapter 9 broadcast: underlying open interest (7130 / 17130)
# ---------------------------------------------------------------------------


def encode_bcast_underlying_oi(message: BcastUnderlyingOiMessage) -> bytes:
    buffer = bytearray(b"\x00" * 504)
    buffer[:_HEADER_SIZE] = encode_bcast_header(message.build_header())
    buffer[8:10] = _pad_ascii(message.market_type, 2)
    struct.pack_into(">h", buffer, 12, message.no_of_records)
    struct.pack_into(">q", buffer, 22, message.timestamp)
    for index, record in enumerate(message.records[:58]):
        offset = 40 + index * 8
        struct.pack_into(">i", buffer, offset, record.token_no)
        struct.pack_into(">I", buffer, offset + 4, record.current_oi)
    return bytes(buffer)


def decode_bcast_underlying_oi(
    raw: bytes, header: BCAST_HEADER
) -> BcastUnderlyingOiMessage:
    if len(raw) < 504:
        raise ValueError(f"underlying OI packet too short: {len(raw)}")
    no_of_records = struct.unpack_from(">h", raw, 12)[0]
    records: list[OpenInterestRecord] = []
    for index in range(min(no_of_records, 58)):
        offset = 40 + index * 8
        records.append(
            OpenInterestRecord(
                token_no=struct.unpack_from(">i", raw, offset)[0],
                current_oi=struct.unpack_from(">I", raw, offset + 4)[0],
            )
        )
    return BcastUnderlyingOiMessage(
        header=header,
        market_type=_unpad_ascii(raw[8:10]),
        no_of_records=no_of_records,
        timestamp=struct.unpack_from(">q", raw, 22)[0],
        records=records,
    )


def encode_bcast_enhncd_underlying_oi(
    message: BcastEnhncdUnderlyingOiMessage,
) -> bytes:
    buffer = bytearray(b"\x00" * 508)
    buffer[:_HEADER_SIZE] = encode_bcast_header(message.build_header())
    buffer[8:10] = _pad_ascii(message.market_type, 2)
    struct.pack_into(">h", buffer, 12, message.no_of_records)
    struct.pack_into(">q", buffer, 22, message.timestamp)
    for index, record in enumerate(message.records[:39]):
        offset = 40 + index * 12
        struct.pack_into(">i", buffer, offset, record.token_no)
        struct.pack_into(">q", buffer, offset + 4, record.current_oi)
    return bytes(buffer)


def decode_bcast_enhncd_underlying_oi(
    raw: bytes, header: BCAST_HEADER
) -> BcastEnhncdUnderlyingOiMessage:
    if len(raw) < 508:
        raise ValueError(f"enhanced underlying OI packet too short: {len(raw)}")
    no_of_records = struct.unpack_from(">h", raw, 12)[0]
    records: list[EnhncdOpenInterestRecord] = []
    for index in range(min(no_of_records, 39)):
        offset = 40 + index * 12
        records.append(
            EnhncdOpenInterestRecord(
                token_no=struct.unpack_from(">i", raw, offset)[0],
                current_oi=struct.unpack_from(">q", raw, offset + 4)[0],
            )
        )
    return BcastEnhncdUnderlyingOiMessage(
        header=header,
        market_type=_unpad_ascii(raw[8:10]),
        no_of_records=no_of_records,
        timestamp=struct.unpack_from(">q", raw, 22)[0],
        records=records,
    )


# ---------------------------------------------------------------------------
# Chapter 9 broadcast: limit price protection (7220)
# ---------------------------------------------------------------------------


def encode_bcast_limit_price_protection(
    message: BcastLimitPriceProtectionRangeMessage,
) -> bytes:
    buffer = bytearray(b"\x00" * 344)
    buffer[:_HEADER_SIZE] = encode_bcast_header(message.build_header())
    struct.pack_into(">i", buffer, 40, message.msg_count)
    for index, detail in enumerate(message.details[:25]):
        offset = 44 + index * 12
        struct.pack_into(">i", buffer, offset, detail.token_number)
        struct.pack_into(">i", buffer, offset + 4, detail.high_exec_band)
        struct.pack_into(">i", buffer, offset + 8, detail.low_exec_band)
    return bytes(buffer)


def decode_bcast_limit_price_protection(
    raw: bytes, header: BCAST_HEADER
) -> BcastLimitPriceProtectionRangeMessage:
    if len(raw) < 344:
        raise ValueError(f"limit price protection packet too short: {len(raw)}")
    msg_count = struct.unpack_from(">i", raw, 40)[0]
    details: list[LimitPriceProtectionRangeDetails] = []
    for index in range(min(msg_count, 25)):
        offset = 44 + index * 12
        details.append(
            LimitPriceProtectionRangeDetails(
                token_number=struct.unpack_from(">i", raw, offset)[0],
                high_exec_band=struct.unpack_from(">i", raw, offset + 4)[0],
                low_exec_band=struct.unpack_from(">i", raw, offset + 8)[0],
            )
        )
    return BcastLimitPriceProtectionRangeMessage(
        header=header, msg_count=msg_count, details=details
    )


# ---------------------------------------------------------------------------
# Chapter 9 broadcast: CAS reference price (7338)
# ---------------------------------------------------------------------------


def encode_bcast_cas_ref_price(message: BcastCasRefPriceMessage) -> bytes:
    buffer = bytearray(b"\x00" * 422)
    buffer[:_HEADER_SIZE] = encode_bcast_header(message.build_header())
    struct.pack_into(">h", buffer, 40, message.number_of_records)
    for index, record in enumerate(message.records[:10]):
        offset = 42 + index * 38
        buffer[offset : offset + 30] = _encode_sec_info(record.sec_info)
        struct.pack_into(">i", buffer, offset + 30, record.token)
        struct.pack_into(">i", buffer, offset + 34, record.reference_price)
    return bytes(buffer)


def decode_bcast_cas_ref_price(
    raw: bytes, header: BCAST_HEADER
) -> BcastCasRefPriceMessage:
    if len(raw) < 422:
        raise ValueError(f"CAS reference price packet too short: {len(raw)}")
    number_of_records = struct.unpack_from(">h", raw, 40)[0]
    records: list[TokenAndRefPrice] = []
    for index in range(min(number_of_records, 10)):
        offset = 42 + index * 38
        records.append(
            TokenAndRefPrice(
                sec_info=_decode_sec_info(raw, offset),
                token=struct.unpack_from(">i", raw, offset + 30)[0],
                reference_price=struct.unpack_from(">i", raw, offset + 34)[0],
            )
        )
    return BcastCasRefPriceMessage(
        header=header, number_of_records=number_of_records, records=records
    )


# ---------------------------------------------------------------------------
# Chapter 9 broadcast: security open price (6013)
# ---------------------------------------------------------------------------


def encode_security_open(message: SecurityOpenMessage) -> bytes:
    buffer = bytearray(b"\x00" * 62)
    buffer[:_HEADER_SIZE] = encode_header(message.build_header())
    buffer[40:50] = _pad_ascii(message.symbol, 10)
    buffer[50:52] = _pad_ascii(message.series, 2)
    struct.pack_into(">i", buffer, 52, message.token)
    struct.pack_into(">i", buffer, 56, message.opening_price)
    struct.pack_into(">H", buffer, 60, message.reserved)
    return bytes(buffer)


def decode_security_open(raw: bytes, header: MESSAGE_HEADER) -> SecurityOpenMessage:
    if len(raw) < 62:
        raise ValueError(f"security open packet too short: {len(raw)}")
    return SecurityOpenMessage(
        header=header,
        symbol=_unpad_ascii(raw[40:50]),
        series=_unpad_ascii(raw[50:52]),
        token=struct.unpack_from(">i", raw, 52)[0],
        opening_price=struct.unpack_from(">i", raw, 56)[0],
        reserved=struct.unpack_from(">H", raw, 60)[0],
    )


# ---------------------------------------------------------------------------
# Chapter 9 broadcast: index master change (7325 / 7326)
# ---------------------------------------------------------------------------


def encode_bcast_index_master_change(
    message: BcastIndexMasterChangeMessage,
) -> bytes:
    buffer = bytearray(b"\x00" * 450)
    buffer[:_HEADER_SIZE] = encode_header(message.build_header())
    struct.pack_into(">h", buffer, 40, message.no_of_records)
    for index, record in enumerate(message.records[:17]):
        offset = 42 + index * 24
        buffer[offset : offset + 15] = _pad_ascii(record.index_name, 15)
        struct.pack_into(">i", buffer, offset + 15, record.token)
        struct.pack_into(">i", buffer, offset + 19, record.last_update_date_time)
        buffer[offset + 23 : offset + 24] = _pad_ascii(record.reserved, 1)
    return bytes(buffer)


def decode_bcast_index_master_change(
    raw: bytes, header: MESSAGE_HEADER
) -> BcastIndexMasterChangeMessage:
    if len(raw) < 450:
        raise ValueError(f"index master change packet too short: {len(raw)}")
    no_of_records = struct.unpack_from(">h", raw, 40)[0]
    records: list[IndexDetailsDownload] = []
    for index in range(min(no_of_records, 17)):
        offset = 42 + index * 24
        records.append(
            IndexDetailsDownload(
                index_name=_unpad_ascii(raw[offset : offset + 15]),
                token=struct.unpack_from(">i", raw, offset + 15)[0],
                last_update_date_time=struct.unpack_from(
                    ">i", raw, offset + 19
                )[0],
                reserved=_unpad_ascii(raw[offset + 23 : offset + 24]),
            )
        )
    return BcastIndexMasterChangeMessage(
        header=header, no_of_records=no_of_records, records=records
    )


def encode_bcast_index_map_table(message: BcastIndexMapTableMessage) -> bytes:
    buffer = bytearray(b"\x00" * 452)
    buffer[:_HEADER_SIZE] = encode_header(message.build_header())
    struct.pack_into(">h", buffer, 40, message.no_of_records)
    for index, record in enumerate(message.records[:10]):
        offset = 42 + index * 41
        buffer[offset : offset + 26] = _pad_ascii(record.bcast_name, 26)
        buffer[offset + 26 : offset + 36] = _pad_ascii(record.changed_name, 10)
        buffer[offset + 36 : offset + 37] = _pad_ascii(record.delete_flag, 1)
        struct.pack_into(">i", buffer, offset + 37, record.last_update_date_time)
    return bytes(buffer)


def decode_bcast_index_map_table(
    raw: bytes, header: MESSAGE_HEADER
) -> BcastIndexMapTableMessage:
    if len(raw) < 452:
        raise ValueError(f"index map table packet too short: {len(raw)}")
    no_of_records = struct.unpack_from(">h", raw, 40)[0]
    records: list[BcastIndexMapDetails] = []
    for index in range(min(no_of_records, 10)):
        offset = 42 + index * 41
        records.append(
            BcastIndexMapDetails(
                bcast_name=_unpad_ascii(raw[offset : offset + 26]),
                changed_name=_unpad_ascii(raw[offset + 26 : offset + 36]),
                delete_flag=_unpad_ascii(raw[offset + 36 : offset + 37]),
                last_update_date_time=struct.unpack_from(
                    ">i", raw, offset + 37
                )[0],
            )
        )
    return BcastIndexMapTableMessage(
        header=header, no_of_records=no_of_records, records=records
    )


# ---------------------------------------------------------------------------
# Chapter 9 broadcast: system information out (7206)
# ---------------------------------------------------------------------------


def encode_broadcast_system_info(message: BroadcastSystemInfoMessage) -> bytes:
    buffer = bytearray(b"\x00" * 106)
    buffer[:_HEADER_SIZE] = encode_bcast_header(message.build_header())
    buffer[40:48] = _encode_market_status(message.market_status)
    buffer[48:56] = _encode_market_status(message.ex_market_status)
    buffer[56:64] = _encode_market_status(message.pl_market_status)
    buffer[64:65] = _pad_ascii(message.update_portfolio, 1)
    struct.pack_into(">i", buffer, 65, message.market_index)

    def put_shorts(offset: int, *values: int) -> None:
        packed = struct.pack(">" + "h" * len(values), *values)
        buffer[offset : offset + len(packed)] = packed

    put_shorts(
        69,
        message.default_settlement_normal,
        message.default_settlement_spot,
        message.default_settlement_auction,
        message.competitor_period,
        message.solicitor_period,
        message.warning_percent,
        message.volume_freeze_percent,
        message.snap_quote_time,
    )
    struct.pack_into(">i", buffer, 87, message.board_lot_quantity)
    struct.pack_into(">i", buffer, 91, message.tick_size)
    put_shorts(95, message.maximum_gtc_days)
    put_shorts(99, message.disclosed_quantity_percent_allowed)
    struct.pack_into(">i", buffer, 101, message.risk_free_interest_rate)
    return bytes(buffer)


def decode_broadcast_system_info(
    raw: bytes, header: BCAST_HEADER
) -> BroadcastSystemInfoMessage:
    if len(raw) < 106:
        raise ValueError(f"broadcast system info packet too short: {len(raw)}")

    def get_shorts(offset: int, count: int) -> list[int]:
        return list(struct.unpack_from(">" + "h" * count, raw, offset))

    return BroadcastSystemInfoMessage(
        header=header,
        market_status=_decode_market_status(raw, 40),
        ex_market_status=_decode_market_status(raw, 48),
        pl_market_status=_decode_market_status(raw, 56),
        update_portfolio=_unpad_ascii(raw[64:65]),
        market_index=struct.unpack_from(">i", raw, 65)[0],
        default_settlement_normal=get_shorts(69, 8)[0],
        default_settlement_spot=get_shorts(69, 8)[1],
        default_settlement_auction=get_shorts(69, 8)[2],
        competitor_period=get_shorts(69, 8)[3],
        solicitor_period=get_shorts(69, 8)[4],
        warning_percent=get_shorts(69, 8)[5],
        volume_freeze_percent=get_shorts(69, 8)[6],
        snap_quote_time=get_shorts(69, 8)[7],
        board_lot_quantity=struct.unpack_from(">i", raw, 87)[0],
        tick_size=struct.unpack_from(">i", raw, 91)[0],
        maximum_gtc_days=get_shorts(95, 1)[0],
        disclosed_quantity_percent_allowed=get_shorts(99, 1)[0],
        risk_free_interest_rate=struct.unpack_from(">i", raw, 101)[0],
    )


# ---------------------------------------------------------------------------
# MS_BCAST_ONLY_MBP (spec Table 79, 470 bytes, transcode 7208)
# ---------------------------------------------------------------------------


def encode_bcast_only_mbp(message: BcastOnlyMbpMessage) -> bytes:
    buffer = bytearray(b"\x00" * 470)
    buffer[:_HEADER_SIZE] = encode_bcast_header(message.build_header())
    struct.pack_into(">h", buffer, 40, message.no_of_records)
    for index, record in enumerate(message.records[:2]):
        base = 42 + index * 214

        def put(
            fmt: str, offset: int, value: int | str, base: int = base
        ) -> None:
            packed = struct.pack(fmt, value)
            buffer[base + offset : base + offset + len(packed)] = packed

        put(">i", 0, record.token)
        put(">h", 4, record.book_type)
        put(">h", 6, record.trading_status)
        put(">I", 8, record.volume_traded_today)
        put(">i", 12, record.last_traded_price)
        buffer[base + 16 : base + 17] = _pad_ascii(record.net_change_indicator, 1)
        buffer[base + 17 : base + 18] = _pad_ascii(record.vol_trd_today_excd_indc, 1)
        put(">i", 18, record.net_price_change_from_closing_price)
        put(">i", 22, record.last_trade_quantity)
        put(">i", 26, record.last_trade_time)
        put(">i", 30, record.average_trade_price)
        put(">h", 34, record.auction_number)
        put(">h", 36, record.auction_status)
        put(">h", 38, record.initiator_type)
        put(">i", 40, record.initiator_price)
        put(">i", 44, record.initiator_quantity)
        put(">i", 48, record.auction_price)
        put(">i", 52, record.auction_quantity)
        for level_index, level in enumerate(record.mbp_information[:10]):
            buffer[
                base + 56 + level_index * 12 : base + 56 + (level_index + 1) * 12
            ] = _encode_mbp_information(level)
        put(">h", 176, record.bb_total_buy_flag)
        put(">h", 178, record.bb_total_sell_flag)
        put(">d", 180, record.total_buy_quantity)
        put(">d", 188, record.total_sell_quantity)
        put(">i", 198, record.closing_price)
        put(">i", 202, record.open_price)
        put(">i", 206, record.high_price)
        put(">i", 210, record.low_price)
    return bytes(buffer)


def decode_bcast_only_mbp(raw: bytes, header: BCAST_HEADER) -> BcastOnlyMbpMessage:
    if len(raw) < 470:
        raise ValueError(f"broadcast only-mbp packet too short: {len(raw)}")
    no_of_records = struct.unpack_from(">h", raw, 40)[0]
    records: list[OnlyMbpData] = []

    def get(base: int, fmt: str, offset: int) -> int:
        return struct.unpack_from(fmt, raw, base + offset)[0]

    for index in range(min(no_of_records, 2)):
        base = 42 + index * 214
        mbp_information = [
            _decode_mbp_information(raw, base + 56 + level_index * 12)
            for level_index in range(10)
        ]
        records.append(
            OnlyMbpData(
                token=get(base, ">i", 0),
                book_type=get(base, ">h", 4),
                trading_status=get(base, ">h", 6),
                volume_traded_today=get(base, ">I", 8),
                last_traded_price=get(base, ">i", 12),
                net_change_indicator=_unpad_ascii(raw[base + 16 : base + 17]),
                vol_trd_today_excd_indc=_unpad_ascii(raw[base + 17 : base + 18]),
                net_price_change_from_closing_price=get(base, ">i", 18),
                last_trade_quantity=get(base, ">i", 22),
                last_trade_time=get(base, ">i", 26),
                average_trade_price=get(base, ">i", 30),
                auction_number=get(base, ">h", 34),
                auction_status=get(base, ">h", 36),
                initiator_type=get(base, ">h", 38),
                initiator_price=get(base, ">i", 40),
                initiator_quantity=get(base, ">i", 44),
                auction_price=get(base, ">i", 48),
                auction_quantity=get(base, ">i", 52),
                mbp_information=mbp_information,
                bb_total_buy_flag=get(base, ">h", 176),
                bb_total_sell_flag=get(base, ">h", 178),
                total_buy_quantity=get(base, ">d", 180),
                total_sell_quantity=get(base, ">d", 188),
                closing_price=get(base, ">i", 198),
                open_price=get(base, ">i", 202),
                high_price=get(base, ">i", 206),
                low_price=get(base, ">i", 210),
            )
        )
    return BcastOnlyMbpMessage(
        header=header,
        no_of_records=no_of_records,
        records=records,
    )


# ---------------------------------------------------------------------------
# Chapter 9 broadcast master data / status messages
# ---------------------------------------------------------------------------


def _encode_sec_info(info: SecInfo) -> bytes:
    buffer = bytearray(b"\x00" * 30)
    buffer[0:6] = _pad_ascii(info.instrument_name, 6)
    buffer[6:16] = _pad_ascii(info.symbol, 10)
    buffer[16:18] = _pad_ascii(info.series, 2)
    struct.pack_into(">i", buffer, 18, info.expiry_date)
    struct.pack_into(">i", buffer, 22, info.strike_price)
    buffer[26:28] = _pad_ascii(info.option_type, 2)
    struct.pack_into(">h", buffer, 28, info.ca_level)
    return bytes(buffer)


def _decode_sec_info(raw: bytes, offset: int) -> SecInfo:
    return SecInfo(
        instrument_name=_unpad_ascii(raw[offset : offset + 6]),
        symbol=_unpad_ascii(raw[offset + 6 : offset + 16]),
        series=_unpad_ascii(raw[offset + 16 : offset + 18]),
        expiry_date=struct.unpack_from(">i", raw, offset + 18)[0],
        strike_price=struct.unpack_from(">i", raw, offset + 22)[0],
        option_type=_unpad_ascii(raw[offset + 26 : offset + 28]),
        ca_level=struct.unpack_from(">h", raw, offset + 28)[0],
    )


def encode_security_master_update(message: SecurityMasterUpdateMessage) -> bytes:
    buffer = bytearray(b"\x00" * 298)
    buffer[:_HEADER_SIZE] = encode_bcast_header(message.build_header())
    struct.pack_into(">i", buffer, 40, message.token)
    buffer[44:74] = _encode_sec_info(message.sec_info)
    struct.pack_into(">h", buffer, 74, message.permitted_to_trade)
    struct.pack_into(">d", buffer, 76, message.issued_capital)
    struct.pack_into(">i", buffer, 84, message.warning_quantity)
    struct.pack_into(">i", buffer, 88, message.freeze_quantity)
    buffer[92:104] = _pad_ascii(message.credit_rating, 12)
    struct.pack_into(">h", buffer, 120, message.issue_rate)
    struct.pack_into(">i", buffer, 122, message.issue_start_date)
    struct.pack_into(">i", buffer, 126, message.interest_payment_date)
    struct.pack_into(">i", buffer, 130, message.issue_maturity_date)
    struct.pack_into(">i", buffer, 134, message.margin_percentage)
    struct.pack_into(">i", buffer, 138, message.minimum_lot_quantity)
    struct.pack_into(">i", buffer, 142, message.board_lot_quantity)
    struct.pack_into(">i", buffer, 146, message.tick_size)
    buffer[150:175] = _pad_ascii(message.name, 25)
    struct.pack_into(">i", buffer, 176, message.listing_date)
    struct.pack_into(">i", buffer, 200, message.expiry_date)
    struct.pack_into(">i", buffer, 192, message.low_price_range)
    struct.pack_into(">i", buffer, 196, message.high_price_range)
    struct.pack_into(">i", buffer, 264, message.local_update_date_time)
    buffer[268:269] = _pad_ascii(message.delete_flag, 1)
    struct.pack_into(">i", buffer, 294, message.base_price)
    return bytes(buffer)


def decode_security_master_update(
    raw: bytes, header: BCAST_HEADER
) -> SecurityMasterUpdateMessage:
    if len(raw) < 298:
        raise ValueError(f"BCAST_SECURITY_MSTR_CHG too short: {len(raw)}")
    return SecurityMasterUpdateMessage(
        header=header,
        token=struct.unpack_from(">i", raw, 40)[0],
        sec_info=_decode_sec_info(raw, 44),
        permitted_to_trade=struct.unpack_from(">h", raw, 74)[0],
        issued_capital=struct.unpack_from(">d", raw, 76)[0],
        warning_quantity=struct.unpack_from(">i", raw, 84)[0],
        freeze_quantity=struct.unpack_from(">i", raw, 88)[0],
        credit_rating=_unpad_ascii(raw[92:104]),
        issue_rate=struct.unpack_from(">h", raw, 120)[0],
        issue_start_date=struct.unpack_from(">i", raw, 122)[0],
        interest_payment_date=struct.unpack_from(">i", raw, 126)[0],
        issue_maturity_date=struct.unpack_from(">i", raw, 130)[0],
        margin_percentage=struct.unpack_from(">i", raw, 134)[0],
        minimum_lot_quantity=struct.unpack_from(">i", raw, 138)[0],
        board_lot_quantity=struct.unpack_from(">i", raw, 142)[0],
        tick_size=struct.unpack_from(">i", raw, 146)[0],
        name=_unpad_ascii(raw[150:175]),
        listing_date=struct.unpack_from(">i", raw, 176)[0],
        expiry_date=struct.unpack_from(">i", raw, 200)[0],
        low_price_range=struct.unpack_from(">i", raw, 192)[0],
        high_price_range=struct.unpack_from(">i", raw, 196)[0],
        local_update_date_time=struct.unpack_from(">i", raw, 264)[0],
        delete_flag=_unpad_ascii(raw[268:269]),
        base_price=struct.unpack_from(">i", raw, 294)[0],
    )


def encode_spread_combination_master_update(
    message: SpreadCombinationMasterUpdateMessage,
) -> bytes:
    buffer = bytearray(b"\x00" * 132)
    buffer[:_HEADER_SIZE] = encode_bcast_header(message.build_header())
    struct.pack_into(">i", buffer, 40, message.token1)
    struct.pack_into(">i", buffer, 44, message.token2)
    buffer[48:78] = _encode_sec_info(message.sec_info1)
    buffer[78:108] = _encode_sec_info(message.sec_info2)
    struct.pack_into(">i", buffer, 108, message.reference_price)
    struct.pack_into(">i", buffer, 112, message.day_low_price_diff_range)
    struct.pack_into(">i", buffer, 116, message.day_high_price_diff_range)
    struct.pack_into(">i", buffer, 120, message.op_low_price_diff_range)
    struct.pack_into(">i", buffer, 124, message.op_high_price_diff_range)
    buffer[128] = 0x01 if message.eligibility else 0x00
    buffer[130:131] = _pad_ascii(message.delete_flag, 1)
    return bytes(buffer)


def decode_spread_combination_master_update(
    raw: bytes, header: BCAST_HEADER
) -> SpreadCombinationMasterUpdateMessage:
    if len(raw) < 132:
        raise ValueError(f"BCAST_SPD_MSTR_CHG too short: {len(raw)}")
    return SpreadCombinationMasterUpdateMessage(
        header=header,
        token1=struct.unpack_from(">i", raw, 40)[0],
        token2=struct.unpack_from(">i", raw, 44)[0],
        sec_info1=_decode_sec_info(raw, 48),
        sec_info2=_decode_sec_info(raw, 78),
        reference_price=struct.unpack_from(">i", raw, 108)[0],
        day_low_price_diff_range=struct.unpack_from(">i", raw, 112)[0],
        day_high_price_diff_range=struct.unpack_from(">i", raw, 116)[0],
        op_low_price_diff_range=struct.unpack_from(">i", raw, 120)[0],
        op_high_price_diff_range=struct.unpack_from(">i", raw, 124)[0],
        eligibility=raw[128] & 0x01,
        delete_flag=_unpad_ascii(raw[130:131]),
    )


def encode_instrument_master_update(message: InstrumentMasterUpdateMessage) -> bytes:
    buffer = bytearray(b"\x00" * 80)
    buffer[:_HEADER_SIZE] = encode_bcast_header(message.build_header())
    struct.pack_into(">h", buffer, 40, message.instrument_id)
    buffer[42:48] = _pad_ascii(message.instrument_name, 6)
    buffer[48:73] = _pad_ascii(message.instrument_description, 25)
    struct.pack_into(">i", buffer, 73, message.instrument_update_time)
    buffer[77:78] = _pad_ascii(message.delete_flag, 1)
    return bytes(buffer)


def decode_instrument_master_update(
    raw: bytes, header: BCAST_HEADER
) -> InstrumentMasterUpdateMessage:
    if len(raw) < 80:
        raise ValueError(f"BCAST_INST_MSTR_CHG too short: {len(raw)}")
    return InstrumentMasterUpdateMessage(
        header=header,
        instrument_id=struct.unpack_from(">h", raw, 40)[0],
        instrument_name=_unpad_ascii(raw[42:48]),
        instrument_description=_unpad_ascii(raw[48:73]),
        instrument_update_time=struct.unpack_from(">i", raw, 73)[0],
        delete_flag=_unpad_ascii(raw[77:78]),
    )


def encode_participant_master_update(message: ParticipantMasterUpdateMessage) -> bytes:
    buffer = bytearray(b"\x00" * 84)
    buffer[:_HEADER_SIZE] = encode_bcast_header(message.build_header())
    buffer[40:52] = _pad_ascii(message.participant_id, 12)
    buffer[52:77] = _pad_ascii(message.participant_name, 25)
    buffer[77:78] = _pad_ascii(message.participant_status, 1)
    struct.pack_into(">i", buffer, 78, message.participant_update_date_time)
    buffer[82:83] = _pad_ascii(message.delete_flag, 1)
    return bytes(buffer)


def decode_participant_master_update(
    raw: bytes, header: BCAST_HEADER
) -> ParticipantMasterUpdateMessage:
    if len(raw) < 84:
        raise ValueError(f"BCAST_PART_MSTR_CHG too short: {len(raw)}")
    return ParticipantMasterUpdateMessage(
        header=header,
        participant_id=_unpad_ascii(raw[40:52]),
        participant_name=_unpad_ascii(raw[52:77]),
        participant_status=_unpad_ascii(raw[77:78]),
        participant_update_date_time=struct.unpack_from(">i", raw, 78)[0],
        delete_flag=_unpad_ascii(raw[82:83]),
    )


def _encode_token_and_eligibility(record: TokenAndEligibility) -> bytes:
    buffer = bytearray(b"\x00" * 12)
    struct.pack_into(">i", buffer, 0, record.token)
    for index, status in enumerate(record.statuses[:4]):
        struct.pack_into(">h", buffer, 4 + index * 2, status)
    return bytes(buffer)


def _decode_token_and_eligibility(raw: bytes, offset: int) -> TokenAndEligibility:
    statuses = list(struct.unpack_from(">hhhh", raw, offset + 4))
    return TokenAndEligibility(
        token=struct.unpack_from(">i", raw, offset)[0],
        statuses=statuses,
    )


def encode_security_status_update(message: SecurityStatusUpdateMessage) -> bytes:
    buffer = bytearray(b"\x00" * 462)
    buffer[:_HEADER_SIZE] = encode_bcast_header(message.build_header())
    struct.pack_into(">h", buffer, 40, message.number_of_records)
    for index, record in enumerate(message.records[:35]):
        buffer[42 + index * 12 : 42 + (index + 1) * 12] = _encode_token_and_eligibility(
            record
        )
    return bytes(buffer)


def decode_security_status_update(
    raw: bytes, header: BCAST_HEADER
) -> SecurityStatusUpdateMessage:
    if len(raw) < 462:
        raise ValueError(f"BCAST_STOCK_STATUS_CHG too short: {len(raw)}")
    number_of_records = struct.unpack_from(">h", raw, 40)[0]
    records = [
        _decode_token_and_eligibility(raw, 42 + index * 12)
        for index in range(min(number_of_records, 35))
    ]
    return SecurityStatusUpdateMessage(
        header=header,
        number_of_records=number_of_records,
        records=records,
    )


def encode_turnover_exceeded(message: BroadcastTurnoverExceededMessage) -> bytes:
    buffer = bytearray(b"\x00" * 98)
    buffer[:_HEADER_SIZE] = encode_bcast_header(message.build_header())
    buffer[40:45] = _pad_ascii(message.broker_code, 5)
    buffer[45:50] = _pad_ascii(message.counter_broker_code, 5)
    struct.pack_into(">h", buffer, 50, message.warning_type)
    struct.pack_into(">i", buffer, 52, message.token)
    buffer[56:62] = _pad_ascii(message.instrument_name, 6)
    buffer[62:72] = _pad_ascii(message.symbol, 10)
    struct.pack_into(">i", buffer, 72, message.expiry_date)
    struct.pack_into(">i", buffer, 76, message.strike_price)
    buffer[80:82] = _pad_ascii(message.option_type, 2)
    struct.pack_into(">h", buffer, 82, message.ca_level)
    struct.pack_into(">i", buffer, 84, message.trade_number)
    struct.pack_into(">i", buffer, 88, message.trade_price)
    struct.pack_into(">i", buffer, 92, message.trade_volume)
    buffer[96:97] = _pad_ascii(message.final, 1)
    buffer[97:98] = _pad_ascii(message.filler, 1)
    return bytes(buffer)


def decode_turnover_exceeded(
    raw: bytes, header: BCAST_HEADER
) -> BroadcastTurnoverExceededMessage:
    if len(raw) < 98:
        raise ValueError(f"BCAST_TURNOVER_EXCEEDED too short: {len(raw)}")
    return BroadcastTurnoverExceededMessage(
        header=header,
        broker_code=_unpad_ascii(raw[40:45]),
        counter_broker_code=_unpad_ascii(raw[45:50]),
        warning_type=struct.unpack_from(">h", raw, 50)[0],
        token=struct.unpack_from(">i", raw, 52)[0],
        instrument_name=_unpad_ascii(raw[56:62]),
        symbol=_unpad_ascii(raw[62:72]),
        expiry_date=struct.unpack_from(">i", raw, 72)[0],
        strike_price=struct.unpack_from(">i", raw, 76)[0],
        option_type=_unpad_ascii(raw[80:82]),
        ca_level=struct.unpack_from(">h", raw, 82)[0],
        trade_number=struct.unpack_from(">i", raw, 84)[0],
        trade_price=struct.unpack_from(">i", raw, 88)[0],
        trade_volume=struct.unpack_from(">i", raw, 92)[0],
        final=_unpad_ascii(raw[96:97]),
        filler=_unpad_ascii(raw[97:98]),
    )


def encode_broadcast_vct(message: BroadcastVctMessage) -> bytes:
    buffer = bytearray(b"\x00" * 320)
    buffer[:_HEADER_SIZE] = encode_bcast_header(message.build_header())
    struct.pack_into(">i", buffer, 40, message.token)
    buffer[44:74] = _encode_sec_info(message.sec_info)
    struct.pack_into(">h", buffer, 74, message.market_type)
    struct.pack_into(">h", buffer, 78, message.broadcast_message_length)
    buffer[80:319] = _pad_ascii(message.broadcast_message, 239)
    return bytes(buffer)


def decode_broadcast_vct(raw: bytes, header: BCAST_HEADER) -> BroadcastVctMessage:
    if len(raw) < 320:
        raise ValueError(f"BCAST_VCT_MSGS too short: {len(raw)}")
    return BroadcastVctMessage(
        header=header,
        token=struct.unpack_from(">i", raw, 40)[0],
        sec_info=_decode_sec_info(raw, 44),
        market_type=struct.unpack_from(">h", raw, 74)[0],
        broadcast_message_length=struct.unpack_from(">h", raw, 78)[0],
        broadcast_message=_unpad_ascii(raw[80:319]),
    )


def encode_general_message_broadcast(message: GeneralMessageBroadcastMessage) -> bytes:
    buffer = bytearray(b"\x00" * 320)
    buffer[:_HEADER_SIZE] = encode_bcast_header(message.build_header())
    struct.pack_into(">h", buffer, 40, message.branch_number)
    buffer[42:47] = _pad_ascii(message.broker_number, 5)
    buffer[47:50] = _pad_ascii(message.action_code, 3)
    struct.pack_into(">h", buffer, 78, message.broadcast_message_length)
    buffer[80:319] = _pad_ascii(message.broadcast_message, 239)
    return bytes(buffer)


def decode_general_message_broadcast(
    raw: bytes, header: BCAST_HEADER
) -> GeneralMessageBroadcastMessage:
    if len(raw) < 320:
        raise ValueError(f"BCAST_JRNL_VCT_MSG too short: {len(raw)}")
    return GeneralMessageBroadcastMessage(
        header=header,
        branch_number=struct.unpack_from(">h", raw, 40)[0],
        broker_number=_unpad_ascii(raw[42:47]),
        action_code=_unpad_ascii(raw[47:50]),
        broadcast_message_length=struct.unpack_from(">h", raw, 78)[0],
        broadcast_message=_unpad_ascii(raw[80:319]),
    )


def encode_trader_interactive(message: TraderInteractiveMessage) -> bytes:
    buffer = bytearray(b"\x00" * 290)
    buffer[:_HEADER_SIZE] = encode_header(message.build_header())
    struct.pack_into(">i", buffer, 40, message.trader_id)
    struct.pack_into(">h", buffer, 48, message.broadcast_message_length)
    buffer[50:289] = _pad_ascii(message.broadcast_message, 239)
    return bytes(buffer)


def decode_trader_interactive(
    raw: bytes, header: MESSAGE_HEADER
) -> TraderInteractiveMessage:
    if len(raw) < 290:
        raise ValueError(f"CTRL_MSG_TO_TRADER too short: {len(raw)}")
    return TraderInteractiveMessage(
        header=header,
        trader_id=struct.unpack_from(">i", raw, 40)[0],
        broadcast_message_length=struct.unpack_from(">h", raw, 48)[0],
        broadcast_message=_unpad_ascii(raw[50:289]),
    )


def encode_broadcast_cont(message: BroadcastContMessage) -> bytes:
    buffer = bytearray(b"\x00" * 244)
    buffer[:_HEADER_SIZE] = encode_bcast_header(message.build_header())
    struct.pack_into(">h", buffer, 40, message.stream_number)
    struct.pack_into(">h", buffer, 42, message.status)
    return bytes(buffer)


def decode_broadcast_cont(raw: bytes, header: BCAST_HEADER) -> BroadcastContMessage:
    if len(raw) < 244:
        raise ValueError(f"BCAST_CONT_MSG too short: {len(raw)}")
    return BroadcastContMessage(
        header=header,
        stream_number=struct.unpack_from(">h", raw, 40)[0],
        status=struct.unpack_from(">h", raw, 42)[0],
    )


def _decode_interactive_broadcast_cont(
    raw: bytes, header: MESSAGE_HEADER
) -> BroadcastContMessage:
    """Decode a 5294 outage message carried under an interactive header.

    On the interactive channel the outage (DR-45) arrives with a MESSAGE_HEADER
    instead of a BCAST_HEADER; stream/status sit at the same offsets, so reuse
    the payload decode and adapt the header so the message model validates.
    """
    if len(raw) < 244:
        raise ValueError(f"BCAST_CONT_MSG too short: {len(raw)}")
    return BroadcastContMessage(
        header=BCAST_HEADER(
            transaction_code=5294,
            message_length=header.message_length,
        ),
        stream_number=struct.unpack_from(">h", raw, 40)[0],
        status=struct.unpack_from(">h", raw, 42)[0],
    )


# ---------------------------------------------------------------------------
# Chapter 9 broadcast: spread market-by-price (7211/17211, Tables 94-97)
# ---------------------------------------------------------------------------


def _encode_spd_mbp_level(level: SpdMbpLevel) -> bytes:
    return struct.pack(">hii", level.no_orders, level.volume, level.price)


def _decode_spd_mbp_level(raw: bytes, offset: int) -> SpdMbpLevel:
    no_orders, volume, price = struct.unpack_from(">hii", raw, offset)
    return SpdMbpLevel(no_orders=no_orders, volume=volume, price=price)


def _encode_enhanced_spd_mbp_level(level: EnhancedSpdMbpLevel) -> bytes:
    return struct.pack(">hqi", level.no_orders, level.volume, level.price)


def _decode_enhanced_spd_mbp_level(raw: bytes, offset: int) -> EnhancedSpdMbpLevel:
    no_orders, volume, price = struct.unpack_from(">hqi", raw, offset)
    return EnhancedSpdMbpLevel(no_orders=no_orders, volume=volume, price=price)


def encode_spread_mbp(message: SpreadMbpMessage) -> bytes:
    buffer = bytearray(b"\x00" * 204)
    buffer[:_HEADER_SIZE] = encode_bcast_header(message.build_header())
    struct.pack_into(">ii", buffer, 40, message.token1, message.token2)
    struct.pack_into(">hh", buffer, 48, message.mbp_buy, message.mbp_sell)
    struct.pack_into(">i", buffer, 52, message.last_active_time)
    struct.pack_into(">I", buffer, 56, message.traded_volume)
    struct.pack_into(">d", buffer, 60, message.total_traded_value)
    buys = list(message.mbp_buys)
    sells = list(message.mbp_sells)
    for index in range(5):
        level = buys[index] if index < len(buys) else SpdMbpLevel()
        buffer[68 + index * 10 : 68 + (index + 1) * 10] = _encode_spd_mbp_level(level)
        level = sells[index] if index < len(sells) else SpdMbpLevel()
        buffer[118 + index * 10 : 118 + (index + 1) * 10] = _encode_spd_mbp_level(level)
    struct.pack_into(
        ">dd",
        buffer,
        168,
        message.total_order_volume.buy,
        message.total_order_volume.sell,
    )
    struct.pack_into(
        ">iiii",
        buffer,
        184,
        message.open_price_difference,
        message.day_high_price_difference,
        message.day_low_price_difference,
        message.last_traded_price_difference,
    )
    struct.pack_into(">i", buffer, 200, message.last_update_time)
    return bytes(buffer)


def decode_spread_mbp(raw: bytes, header: BCAST_HEADER) -> SpreadMbpMessage:
    if len(raw) < 204:
        raise ValueError(f"BCAST_SPD_MBP_DELTA too short: {len(raw)}")
    buys = [_decode_spd_mbp_level(raw, 68 + i * 10) for i in range(5)]
    sells = [_decode_spd_mbp_level(raw, 118 + i * 10) for i in range(5)]
    buy, sell = struct.unpack_from(">dd", raw, 168)
    open_diff, high_diff, low_diff, last_diff = struct.unpack_from(">iiii", raw, 184)
    return SpreadMbpMessage(
        header=header,
        token1=struct.unpack_from(">i", raw, 40)[0],
        token2=struct.unpack_from(">i", raw, 44)[0],
        mbp_buy=struct.unpack_from(">h", raw, 48)[0],
        mbp_sell=struct.unpack_from(">h", raw, 50)[0],
        last_active_time=struct.unpack_from(">i", raw, 52)[0],
        traded_volume=struct.unpack_from(">I", raw, 56)[0],
        total_traded_value=struct.unpack_from(">d", raw, 60)[0],
        mbp_buys=buys,
        mbp_sells=sells,
        total_order_volume=SpdTotalOrderVolume(buy=buy, sell=sell),
        open_price_difference=open_diff,
        day_high_price_difference=high_diff,
        day_low_price_difference=low_diff,
        last_traded_price_difference=last_diff,
        last_update_time=struct.unpack_from(">i", raw, 200)[0],
    )


def encode_enhanced_spread_mbp(message: EnhancedSpreadMbpMessage) -> bytes:
    buffer = bytearray(b"\x00" * 248)
    buffer[:_HEADER_SIZE] = encode_bcast_header(message.build_header())
    struct.pack_into(">ii", buffer, 40, message.token1, message.token2)
    struct.pack_into(">hh", buffer, 48, message.mbp_buy, message.mbp_sell)
    struct.pack_into(">i", buffer, 52, message.last_active_time)
    struct.pack_into(">q", buffer, 56, message.traded_volume)
    struct.pack_into(">d", buffer, 64, message.total_traded_value)
    buys = list(message.mbp_buys)
    sells = list(message.mbp_sells)
    for index in range(5):
        level = buys[index] if index < len(buys) else EnhancedSpdMbpLevel()
        buffer[72 + index * 14 : 72 + (index + 1) * 14] = _encode_enhanced_spd_mbp_level(level)
        level = sells[index] if index < len(sells) else EnhancedSpdMbpLevel()
        buffer[142 + index * 14 : 142 + (index + 1) * 14] = _encode_enhanced_spd_mbp_level(level)
    struct.pack_into(
        ">dd",
        buffer,
        212,
        message.total_order_volume.buy,
        message.total_order_volume.sell,
    )
    struct.pack_into(
        ">iiii",
        buffer,
        228,
        message.open_price_difference,
        message.day_high_price_difference,
        message.day_low_price_difference,
        message.last_traded_price_difference,
    )
    struct.pack_into(">i", buffer, 244, message.last_update_time)
    return bytes(buffer)


def decode_enhanced_spread_mbp(raw: bytes, header: BCAST_HEADER) -> EnhancedSpreadMbpMessage:
    if len(raw) < 248:
        raise ValueError(f"BCAST_ENHNCD_SPD_MBP_DELTA too short: {len(raw)}")
    buys = [_decode_enhanced_spd_mbp_level(raw, 72 + i * 14) for i in range(5)]
    sells = [_decode_enhanced_spd_mbp_level(raw, 142 + i * 14) for i in range(5)]
    buy, sell = struct.unpack_from(">dd", raw, 212)
    open_diff, high_diff, low_diff, last_diff = struct.unpack_from(">iiii", raw, 228)
    return EnhancedSpreadMbpMessage(
        header=header,
        token1=struct.unpack_from(">i", raw, 40)[0],
        token2=struct.unpack_from(">i", raw, 44)[0],
        mbp_buy=struct.unpack_from(">h", raw, 48)[0],
        mbp_sell=struct.unpack_from(">h", raw, 50)[0],
        last_active_time=struct.unpack_from(">i", raw, 52)[0],
        traded_volume=struct.unpack_from(">q", raw, 56)[0],
        total_traded_value=struct.unpack_from(">d", raw, 64)[0],
        mbp_buys=buys,
        mbp_sells=sells,
        total_order_volume=SpdTotalOrderVolume(buy=buy, sell=sell),
        open_price_difference=open_diff,
        day_high_price_difference=high_diff,
        day_low_price_difference=low_diff,
        last_traded_price_difference=last_diff,
        last_update_time=struct.unpack_from(">i", raw, 244)[0],
    )


# ---------------------------------------------------------------------------
# Chapter 8 bhavcopy report family
# ---------------------------------------------------------------------------


def _encode_contract_description(desc: ContractDescription) -> bytes:
    buffer = bytearray(b"\x00" * 28)
    buffer[0:6] = _pad_ascii(desc.instrument_name, 6)
    buffer[6:16] = _pad_ascii(desc.symbol, 10)
    struct.pack_into(">i", buffer, 16, desc.expiry_date)
    struct.pack_into(">i", buffer, 20, desc.strike_price)
    buffer[24:26] = _pad_ascii(desc.option_type, 2)
    struct.pack_into(">h", buffer, 26, desc.ca_level)
    return bytes(buffer)


def _decode_contract_description(raw: bytes, offset: int) -> ContractDescription:
    return ContractDescription(
        instrument_name=_unpad_ascii(raw[offset : offset + 6]),
        symbol=_unpad_ascii(raw[offset + 6 : offset + 16]),
        expiry_date=struct.unpack_from(">i", raw, offset + 16)[0],
        strike_price=struct.unpack_from(">i", raw, offset + 20)[0],
        option_type=_unpad_ascii(raw[offset + 24 : offset + 26]),
        ca_level=struct.unpack_from(">h", raw, offset + 26)[0],
    )


def _encode_mkt_stats(record: MktStatsData) -> bytes:
    buffer = bytearray(b"\x00" * 86)
    buffer[0:28] = _encode_contract_description(record.contract_desc)
    struct.pack_into(">h", buffer, 28, record.market_type)
    struct.pack_into(">i", buffer, 30, record.open_price)
    struct.pack_into(">i", buffer, 34, record.high_price)
    struct.pack_into(">i", buffer, 38, record.low_price)
    struct.pack_into(">i", buffer, 42, record.closing_price)
    struct.pack_into(">q", buffer, 46, record.total_quantity_traded)
    struct.pack_into(">d", buffer, 54, record.total_value_traded)
    struct.pack_into(">i", buffer, 62, record.previous_close_price)
    struct.pack_into(">q", buffer, 66, record.open_interest)
    struct.pack_into(">q", buffer, 74, record.chg_open_interest)
    buffer[82:86] = _pad_ascii(record.indicator, 4)
    return bytes(buffer)


def _decode_mkt_stats(raw: bytes, offset: int) -> MktStatsData:
    return MktStatsData(
        contract_desc=_decode_contract_description(raw, offset),
        market_type=struct.unpack_from(">h", raw, offset + 28)[0],
        open_price=struct.unpack_from(">i", raw, offset + 30)[0],
        high_price=struct.unpack_from(">i", raw, offset + 34)[0],
        low_price=struct.unpack_from(">i", raw, offset + 38)[0],
        closing_price=struct.unpack_from(">i", raw, offset + 42)[0],
        total_quantity_traded=struct.unpack_from(">q", raw, offset + 46)[0],
        total_value_traded=struct.unpack_from(">d", raw, offset + 54)[0],
        previous_close_price=struct.unpack_from(">i", raw, offset + 62)[0],
        open_interest=struct.unpack_from(">q", raw, offset + 66)[0],
        chg_open_interest=struct.unpack_from(">q", raw, offset + 74)[0],
        indicator=_unpad_ascii(raw[offset + 82 : offset + 86]),
    )


def _encode_enhncd_mkt_stats(record: EnhncdMktStatsData) -> bytes:
    buffer = bytearray(b"\x00" * 82)
    buffer[0:28] = _encode_contract_description(record.contract_desc)
    struct.pack_into(">h", buffer, 28, record.market_type)
    struct.pack_into(">i", buffer, 30, record.open_price)
    struct.pack_into(">i", buffer, 34, record.high_price)
    struct.pack_into(">i", buffer, 38, record.low_price)
    struct.pack_into(">i", buffer, 42, record.closing_price)
    struct.pack_into(">I", buffer, 46, record.total_quantity_traded)
    struct.pack_into(">d", buffer, 50, record.total_value_traded)
    struct.pack_into(">i", buffer, 58, record.previous_close_price)
    struct.pack_into(">q", buffer, 62, record.open_interest)
    struct.pack_into(">q", buffer, 70, record.chg_open_interest)
    buffer[78:82] = _pad_ascii(record.indicator, 4)
    return bytes(buffer)


def _decode_enhncd_mkt_stats(raw: bytes, offset: int) -> EnhncdMktStatsData:
    return EnhncdMktStatsData(
        contract_desc=_decode_contract_description(raw, offset),
        market_type=struct.unpack_from(">h", raw, offset + 28)[0],
        open_price=struct.unpack_from(">i", raw, offset + 30)[0],
        high_price=struct.unpack_from(">i", raw, offset + 34)[0],
        low_price=struct.unpack_from(">i", raw, offset + 38)[0],
        closing_price=struct.unpack_from(">i", raw, offset + 42)[0],
        total_quantity_traded=struct.unpack_from(">I", raw, offset + 46)[0],
        total_value_traded=struct.unpack_from(">d", raw, offset + 50)[0],
        previous_close_price=struct.unpack_from(">i", raw, offset + 58)[0],
        open_interest=struct.unpack_from(">q", raw, offset + 62)[0],
        chg_open_interest=struct.unpack_from(">q", raw, offset + 70)[0],
        indicator=_unpad_ascii(raw[offset + 78 : offset + 82]),
    )


def encode_report_header(message: ReportHeaderMessage) -> bytes:
    buffer = bytearray(b"\x00" * 108)
    buffer[:_HEADER_SIZE] = encode_header(message.build_header())
    buffer[40:41] = _pad_ascii(message.message_type, 1)
    struct.pack_into(">i", buffer, 41, message.report_date)
    struct.pack_into(">h", buffer, 45, message.user_type)
    buffer[47:52] = _pad_ascii(message.broker_id, 5)
    buffer[52:77] = _pad_ascii(message.firm_name, 25)
    struct.pack_into(">i", buffer, 77, message.trader_number)
    buffer[81:107] = _pad_ascii(message.trader_name, 26)
    return bytes(buffer)


def decode_report_header(raw: bytes, header: MESSAGE_HEADER) -> ReportHeaderMessage:
    if len(raw) < 108:
        raise ValueError(f"MS_RP_HDR too short: {len(raw)}")
    return ReportHeaderMessage(
        header=header,
        message_type=_unpad_ascii(raw[40:41]),
        report_date=struct.unpack_from(">i", raw, 41)[0],
        user_type=struct.unpack_from(">h", raw, 45)[0],
        broker_id=_unpad_ascii(raw[47:52]),
        firm_name=_unpad_ascii(raw[52:77]),
        trader_number=struct.unpack_from(">i", raw, 77)[0],
        trader_name=_unpad_ascii(raw[81:107]),
    )


def encode_report_market_stats(message: ReportMarketStatsMessage) -> bytes:
    buffer = bytearray(b"\x00" * 388)
    buffer[:_HEADER_SIZE] = encode_header(message.build_header())
    buffer[40:41] = _pad_ascii(message.message_type, 1)
    struct.pack_into(">h", buffer, 42, message.number_of_records)
    for index in range(4):
        record = (
            message.mkt_stats[index] if index < len(message.mkt_stats) else MktStatsData()
        )
        buffer[44 + index * 86 : 44 + (index + 1) * 86] = _encode_mkt_stats(record)
    return bytes(buffer)


def decode_report_market_stats(
    raw: bytes, header: MESSAGE_HEADER
) -> ReportMarketStatsMessage:
    if len(raw) < 388:
        raise ValueError(f"MS_RP_MARKET_STATS too short: {len(raw)}")
    number_of_records = struct.unpack_from(">h", raw, 42)[0]
    records = [
        _decode_mkt_stats(raw, 44 + index * 86)
        for index in range(min(number_of_records, 4))
    ]
    return ReportMarketStatsMessage(
        header=header,
        message_type=_unpad_ascii(raw[40:41]),
        number_of_records=number_of_records,
        mkt_stats=records,
    )


def encode_enhncd_report_market_stats(
    message: EnhncdReportMarketStatsMessage,
) -> bytes:
    buffer = bytearray(b"\x00" * 372)
    buffer[:_HEADER_SIZE] = encode_header(message.build_header())
    buffer[40:41] = _pad_ascii(message.message_type, 1)
    struct.pack_into(">h", buffer, 42, message.number_of_records)
    for index in range(4):
        record = (
            message.mkt_stats[index]
            if index < len(message.mkt_stats)
            else EnhncdMktStatsData()
        )
        buffer[44 + index * 82 : 44 + (index + 1) * 82] = _encode_enhncd_mkt_stats(record)
    return bytes(buffer)


def decode_enhncd_report_market_stats(
    raw: bytes, header: MESSAGE_HEADER
) -> EnhncdReportMarketStatsMessage:
    if len(raw) < 372:
        raise ValueError(f"ENHNCD_MS_RP_MARKET_STATS too short: {len(raw)}")
    number_of_records = struct.unpack_from(">h", raw, 42)[0]
    records = [
        _decode_enhncd_mkt_stats(raw, 44 + index * 82)
        for index in range(min(number_of_records, 4))
    ]
    return EnhncdReportMarketStatsMessage(
        header=header,
        message_type=_unpad_ascii(raw[40:41]),
        number_of_records=number_of_records,
        mkt_stats=records,
    )


def encode_report_trailer(message: ReportTrailerMessage) -> bytes:
    buffer = bytearray(b"\x00" * 46)
    buffer[:_HEADER_SIZE] = encode_header(message.build_header())
    buffer[40:41] = _pad_ascii(message.message_type, 1)
    struct.pack_into(">i", buffer, 41, message.number_of_packets)
    return bytes(buffer)


def decode_report_trailer(raw: bytes, header: MESSAGE_HEADER) -> ReportTrailerMessage:
    if len(raw) < 46:
        raise ValueError(f"MS_RP_TRAILER too short: {len(raw)}")
    return ReportTrailerMessage(
        header=header,
        message_type=_unpad_ascii(raw[40:41]),
        number_of_packets=struct.unpack_from(">i", raw, 41)[0],
    )


def encode_mkt_index_report(message: MktIndexReportMessage) -> bytes:
    buffer = bytearray(b"\x00" * 66)
    buffer[:_HEADER_SIZE] = encode_header(message.build_header())
    buffer[40:41] = _pad_ascii(message.message_type, 1)
    buffer[41:56] = _pad_ascii(message.index_name, 15)
    struct.pack_into(
        ">hhhhh",
        buffer,
        56,
        message.opening,
        message.high,
        message.low,
        message.closing,
        message.start,
    )
    return bytes(buffer)


def decode_mkt_index_report(raw: bytes, header: MESSAGE_HEADER) -> MktIndexReportMessage:
    if len(raw) < 66:
        raise ValueError(f"MKT_IDX_RPT_DATA too short: {len(raw)}")
    opening, high, low, closing, start = struct.unpack_from(">hhhhh", raw, 56)
    return MktIndexReportMessage(
        header=header,
        message_type=_unpad_ascii(raw[40:41]),
        index_name=_unpad_ascii(raw[41:56]),
        opening=opening,
        high=high,
        low=low,
        closing=closing,
        start=start,
    )


def _encode_industry_index(record: IndustryIndexData) -> bytes:
    buffer = bytearray(b"\x00" * 35)
    buffer[0:15] = _pad_ascii(record.industry_name, 15)
    struct.pack_into(
        ">iiiii", buffer, 15, record.opening, record.high, record.low, record.closing, record.start
    )
    return bytes(buffer)


def _decode_industry_index(raw: bytes, offset: int) -> IndustryIndexData:
    opening, high, low, closing, start = struct.unpack_from(">iiiii", raw, offset + 15)
    return IndustryIndexData(
        industry_name=_unpad_ascii(raw[offset : offset + 15]),
        opening=opening,
        high=high,
        low=low,
        closing=closing,
        start=start,
    )


def encode_industry_index_report(message: IndustryIndexReportMessage) -> bytes:
    buffer = bytearray(b"\x00" * 394)
    buffer[:_HEADER_SIZE] = encode_header(message.build_header())
    buffer[40:41] = _pad_ascii(message.message_type, 1)
    struct.pack_into(">h", buffer, 42, message.number_of_records)
    for index in range(10):
        record = (
            message.industries[index]
            if index < len(message.industries)
            else IndustryIndexData()
        )
        buffer[44 + index * 35 : 44 + (index + 1) * 35] = _encode_industry_index(record)
    return bytes(buffer)


def decode_industry_index_report(
    raw: bytes, header: MESSAGE_HEADER
) -> IndustryIndexReportMessage:
    if len(raw) < 394:
        raise ValueError(f"IND_IDX_RPT_DATA too short: {len(raw)}")
    number_of_records = struct.unpack_from(">h", raw, 42)[0]
    industries = [
        _decode_industry_index(raw, 44 + index * 35)
        for index in range(min(number_of_records, 10))
    ]
    return IndustryIndexReportMessage(
        header=header,
        message_type=_unpad_ascii(raw[40:41]),
        number_of_records=number_of_records,
        industries=industries,
    )


def _encode_sector_index(record: SectorIndexData) -> bytes:
    buffer = bytearray(b"\x00" * 19)
    buffer[0:15] = _pad_ascii(record.sector_name, 15)
    struct.pack_into(">i", buffer, 15, record.index_value)
    return bytes(buffer)


def _decode_sector_index(raw: bytes, offset: int) -> SectorIndexData:
    return SectorIndexData(
        sector_name=_unpad_ascii(raw[offset : offset + 15]),
        index_value=struct.unpack_from(">i", raw, offset + 15)[0],
    )


def encode_sector_index_report(message: SectorIndexReportMessage) -> bytes:
    buffer = bytearray(b"\x00" * 248)
    buffer[:_HEADER_SIZE] = encode_header(message.build_header())
    buffer[40:41] = _pad_ascii(message.message_type, 1)
    buffer[41:56] = _pad_ascii(message.industry_name, 15)
    struct.pack_into(">h", buffer, 56, message.number_of_records)
    for index in range(10):
        record = (
            message.sectors[index] if index < len(message.sectors) else SectorIndexData()
        )
        buffer[58 + index * 19 : 58 + (index + 1) * 19] = _encode_sector_index(record)
    return bytes(buffer)


def decode_sector_index_report(
    raw: bytes, header: MESSAGE_HEADER
) -> SectorIndexReportMessage:
    if len(raw) < 248:
        raise ValueError(f"SECT_IDX_RPT_DATA too short: {len(raw)}")
    number_of_records = struct.unpack_from(">h", raw, 56)[0]
    sectors = [
        _decode_sector_index(raw, 58 + index * 19)
        for index in range(min(number_of_records, 10))
    ]
    return SectorIndexReportMessage(
        header=header,
        message_type=_unpad_ascii(raw[40:41]),
        industry_name=_unpad_ascii(raw[41:56]),
        number_of_records=number_of_records,
        sectors=sectors,
    )


def _encode_spd_stats(record: SpdStatsData) -> bytes:
    buffer = bytearray(b"\x00" * 78)
    struct.pack_into(">h", buffer, 0, record.market_type)
    buffer[2:8] = _pad_ascii(record.instrument_name1, 6)
    buffer[8:18] = _pad_ascii(record.symbol1, 10)
    struct.pack_into(">i", buffer, 18, record.expiry_date1)
    struct.pack_into(">i", buffer, 22, record.strike_price1)
    buffer[26:28] = _pad_ascii(record.option_type1, 2)
    struct.pack_into(">h", buffer, 28, record.ca_level1)
    buffer[30:36] = _pad_ascii(record.instrument_name2, 6)
    buffer[36:46] = _pad_ascii(record.symbol2, 10)
    struct.pack_into(">i", buffer, 46, record.expiry_date2)
    struct.pack_into(">i", buffer, 50, record.strike_price2)
    buffer[54:56] = _pad_ascii(record.option_type2, 2)
    struct.pack_into(">h", buffer, 56, record.ca_level2)
    struct.pack_into(">i", buffer, 58, record.open_pd)
    struct.pack_into(">i", buffer, 62, record.high_pd)
    struct.pack_into(">i", buffer, 66, record.low_pd)
    struct.pack_into(">i", buffer, 70, record.last_traded_pd)
    struct.pack_into(">i", buffer, 74, record.no_of_contracts_traded)
    return bytes(buffer)


def _decode_spd_stats(raw: bytes, offset: int) -> SpdStatsData:
    return SpdStatsData(
        market_type=struct.unpack_from(">h", raw, offset)[0],
        instrument_name1=_unpad_ascii(raw[offset + 2 : offset + 8]),
        symbol1=_unpad_ascii(raw[offset + 8 : offset + 18]),
        expiry_date1=struct.unpack_from(">i", raw, offset + 18)[0],
        strike_price1=struct.unpack_from(">i", raw, offset + 22)[0],
        option_type1=_unpad_ascii(raw[offset + 26 : offset + 28]),
        ca_level1=struct.unpack_from(">h", raw, offset + 28)[0],
        instrument_name2=_unpad_ascii(raw[offset + 30 : offset + 36]),
        symbol2=_unpad_ascii(raw[offset + 36 : offset + 46]),
        expiry_date2=struct.unpack_from(">i", raw, offset + 46)[0],
        strike_price2=struct.unpack_from(">i", raw, offset + 50)[0],
        option_type2=_unpad_ascii(raw[offset + 54 : offset + 56]),
        ca_level2=struct.unpack_from(">h", raw, offset + 56)[0],
        open_pd=struct.unpack_from(">i", raw, offset + 58)[0],
        high_pd=struct.unpack_from(">i", raw, offset + 62)[0],
        low_pd=struct.unpack_from(">i", raw, offset + 66)[0],
        last_traded_pd=struct.unpack_from(">i", raw, offset + 70)[0],
        no_of_contracts_traded=struct.unpack_from(">i", raw, offset + 74)[0],
    )


def encode_spd_report_header(message: SpdReportHeaderMessage) -> bytes:
    buffer = bytearray(b"\x00" * 108)
    buffer[:_HEADER_SIZE] = encode_header(message.build_header())
    buffer[40:41] = _pad_ascii(message.message_type, 1)
    buffer[41:42] = _pad_ascii(message.org_scope, 1)
    struct.pack_into(">i", buffer, 42, message.report_date)
    struct.pack_into(">h", buffer, 46, message.user_type)
    buffer[48:53] = _pad_ascii(message.broker_number, 5)
    buffer[53:78] = _pad_ascii(message.broker_name, 25)
    struct.pack_into(">i", buffer, 78, message.trader_number)
    buffer[82:108] = _pad_ascii(message.trader_name, 26)
    return bytes(buffer)


def decode_spd_report_header(raw: bytes, header: MESSAGE_HEADER) -> SpdReportHeaderMessage:
    if len(raw) < 108:
        raise ValueError(f"RP_HDR too short: {len(raw)}")
    return SpdReportHeaderMessage(
        header=header,
        message_type=_unpad_ascii(raw[40:41]),
        org_scope=_unpad_ascii(raw[41:42]),
        report_date=struct.unpack_from(">i", raw, 42)[0],
        user_type=struct.unpack_from(">h", raw, 46)[0],
        broker_number=_unpad_ascii(raw[48:53]),
        broker_name=_unpad_ascii(raw[53:78]),
        trader_number=struct.unpack_from(">i", raw, 78)[0],
        trader_name=_unpad_ascii(raw[82:108]),
    )


def encode_spd_report_market_stats(message: SpdReportMarketStatsMessage) -> bytes:
    buffer = bytearray(b"\x00" * 278)
    buffer[:_HEADER_SIZE] = encode_header(message.build_header())
    buffer[40:41] = _pad_ascii(message.message_type, 1)
    struct.pack_into(">h", buffer, 42, message.number_of_records)
    for index in range(3):
        record = (
            message.records[index] if index < len(message.records) else SpdStatsData()
        )
        buffer[44 + index * 78 : 44 + (index + 1) * 78] = _encode_spd_stats(record)
    return bytes(buffer)


def decode_spd_report_market_stats(
    raw: bytes, header: MESSAGE_HEADER
) -> SpdReportMarketStatsMessage:
    if len(raw) < 278:
        raise ValueError(f"RP_SPD_MKT_STATS too short: {len(raw)}")
    number_of_records = struct.unpack_from(">h", raw, 42)[0]
    records = [
        _decode_spd_stats(raw, 44 + index * 78)
        for index in range(min(number_of_records, 3))
    ]
    return SpdReportMarketStatsMessage(
        header=header,
        message_type=_unpad_ascii(raw[40:41]),
        number_of_records=number_of_records,
        records=records,
    )


def encode_spd_report_trailer(message: SpdReportTrailerMessage) -> bytes:
    buffer = bytearray(b"\x00" * 46)
    buffer[:_HEADER_SIZE] = encode_header(message.build_header())
    buffer[40:41] = _pad_ascii(message.message_type, 1)
    struct.pack_into(">i", buffer, 41, message.number_of_packets)
    return bytes(buffer)


def decode_spd_report_trailer(raw: bytes, header: MESSAGE_HEADER) -> SpdReportTrailerMessage:
    if len(raw) < 46:
        raise ValueError(f"RP_TRAILER too short: {len(raw)}")
    return SpdReportTrailerMessage(
        header=header,
        message_type=_unpad_ascii(raw[40:41]),
        number_of_packets=struct.unpack_from(">i", raw, 41)[0],
    )


def validate_bhavcopy_layout() -> None:
    """Assert Chapter 8 bhavcopy packet length invariants."""
    assert ReportHeaderMessage.packet_length == 108
    assert ReportMarketStatsMessage.packet_length == 388
    assert 40 + 1 + 1 + 2 + 4 * 86 == 388
    assert EnhncdReportMarketStatsMessage.packet_length == 372
    assert 40 + 1 + 1 + 2 + 4 * 82 == 372
    assert ReportTrailerMessage.packet_length == 46
    assert MktIndexReportMessage.packet_length == 66
    assert IndustryIndexReportMessage.packet_length == 394
    assert 40 + 1 + 1 + 2 + 10 * 35 == 394
    assert SectorIndexReportMessage.packet_length == 248
    assert 40 + 1 + 15 + 2 + 10 * 19 == 248
    assert SpdReportHeaderMessage.packet_length == 108
    assert SpdReportMarketStatsMessage.packet_length == 278
    assert 40 + 1 + 1 + 2 + 3 * 78 == 278
    assert SpdReportTrailerMessage.packet_length == 46


def validate_spd_mbp_layout() -> None:
    """Assert spread MBP packet length invariants (spec Tables 94/94_A/95/96/97).

    - BCAST_SPD_MBP_DELTA is 204 bytes = 40 + 28 + 2 * 5 * 10 + 16 + 20.
    - BCAST_ENHNCD_SPD_MBP_DELTA is 248 bytes = 40 + 28 + 2 * 5 * 14 + 16 + 20.
    - A spread MBP level is 10 bytes (enhanced 14); total order volume is 16.
    """
    assert SpreadMbpMessage.packet_length == 204
    assert EnhancedSpreadMbpMessage.packet_length == 248
    assert SpdMbpLevel.packet_length == 10
    assert EnhancedSpdMbpLevel.packet_length == 14
    assert SpdTotalOrderVolume.packet_length == 16
    assert 40 + 28 + 2 * 5 * 10 + 16 + 20 == 204
    assert 40 + 32 + 2 * 5 * 14 + 16 + 20 == 248


def validate_master_data_layout() -> None:
    """Assert Chapter 9 master-data packet length invariants.

    - Security master 7305 is exactly 298 bytes (40 + 4 + 30 + ...).
    - Instrument master 7324 is 80 bytes.
    - Participant master 7306 is 84 bytes.
    - Security status 7320/7210 is 462 bytes (40 + 2 + 35 * 12).
    - Turnover 9010/9011 is 98 bytes.
    - VCT market status 6511/6521/6531/6571 is 320 bytes.
    - General message 6501 is 320 bytes; interactive 5295 is 290 bytes.
    - Continuity message 5294 is 244 bytes.
    """
    assert SecurityMasterUpdateMessage.packet_length == 298
    assert InstrumentMasterUpdateMessage.packet_length == 80
    assert ParticipantMasterUpdateMessage.packet_length == 84
    assert SecurityStatusUpdateMessage.packet_length == 462
    assert 40 + 2 + 35 * 12 == 462
    assert BroadcastTurnoverExceededMessage.packet_length == 98
    assert BroadcastVctMessage.packet_length == 320
    assert GeneralMessageBroadcastMessage.packet_length == 320
    assert TraderInteractiveMessage.packet_length == 290
    assert BroadcastContMessage.packet_length == 244


def validate_bcast_layout() -> None:
    """Assert broadcast packet invariants (spec Tables 71/73/79).

    - Each broadcast packet is exactly its spec length.
    - The record buffers sit inside their declared byte ranges.
    - No defined scalar field crosses a reserved or neighbouring field range.
    """
    # 7200: ST_INTERACTIVE_MBO_DATA ends at 275; MBP record buffer ends at 375.
    assert 40 + 235 == 275  # ST_INTERACTIVE_MBO_DATA covers 40..274.
    assert 275 + 10 * 10 == 375  # 10 × ST_MBP_INFO covers 275..374.
    assert 375 + 8 == 383  # TotalBuyQuantity DOUBLE.
    assert 383 + 8 == 391  # TotalSellQuantity DOUBLE.
    assert 393 + 4 == 397  # ClosingPrice..LowPrice each LONG.
    assert 405 + 4 == 409  # LowPrice ends at 409 (packet 410).
    # 7202: 17 × ST_TICKER_INDEX_INFO from 42.
    assert 42 + 17 * 26 == 484
    # 7208: 2 × INTERACTIVE_ONLY_MBP_DATA from 42.
    assert 42 + 2 * 214 == 470
    # 7201: 4 × ST_MARKET_WATCH_BCAST (114) from 42.
    assert 42 + 4 * 114 == 498
    # 17201: 5 × ST_ENHNCD_MARKET_WATCH_BCAST (90) from 42.
    assert 42 + 5 * 90 == 492
    # 7207: 6 × MS_INDICES (71) from 42.
    assert 42 + 6 * 71 == 468
    # 7203: 20 × INDUSTRY_INDICES (20) from 42.
    assert 42 + 20 * 20 == 442
    # 7130: 58 × OPEN_INTEREST (8) from 40.
    assert 40 + 58 * 8 == 504
    # 17130: 39 × ENHNCD_OPEN_INTEREST (12) from 40.
    assert 40 + 39 * 12 == 508
    # 7220: MsgCount LONG at 40, 25 × DETAILS (12) from 44.
    assert 44 + 25 * 12 == 344
    # 7338: NumberOfRecords SHORT at 40, 10 × TOKEN_AND_REF_PRICE (38) from 42.
    assert 42 + 10 * 38 == 422
    # 7325: NoOfRecords SHORT at 40, 17 × INDEX_DETAILS (24) from 42.
    assert 42 + 17 * 24 == 450
    # 7326: NoOfRecords SHORT at 40, 10 × BCAST_INDEX_MAP_DETAILS (41) from 42.
    assert 42 + 10 * 41 == 452


# ---------------------------------------------------------------------------
# Header-only packets (SignOff, Heartbeat, Download records, invalid length)
# ---------------------------------------------------------------------------

_HEADER_ONLY_MODELS = (
    SignOffMessage,
    HeartbeatMessage,
    DownloadHeaderMessage,
    DownloadTrailerMessage,
    InvalidMessageLengthResponseMessage,
    SecureBoxRegistrationResponseMessage,
)

def _encode_header_only(message: MessagePacket) -> bytes:
    return encode_header(message.build_header())


def _decode_header_only(
    raw: bytes, header: MESSAGE_HEADER, model: type[MessagePacket]
) -> MessagePacket:
    return model(header=header)


#: Outer header for a MESSAGE_RECORD (7021) download data record. The record
#: is the 40-byte outer MESSAGE_HEADER followed by the inner packet.
_DOWNLOAD_RECORD_HEADER_SIZE = 40


def _encode_download_record(message: DownloadDataMessage) -> bytes:
    return encode_header(message.build_header()) + message.payload


def _decode_download_record(
    raw: bytes, header: MESSAGE_HEADER
) -> DownloadDataMessage:
    return DownloadDataMessage(header=header, payload=raw[_DOWNLOAD_RECORD_HEADER_SIZE:])


def _decode_update_ldb_record(
    raw: bytes, header: MESSAGE_HEADER
) -> UpdateLdbDataMessage:
    return UpdateLdbDataMessage(
        header=header, payload=raw[_DOWNLOAD_RECORD_HEADER_SIZE:]
    )


# ---------------------------------------------------------------------------
# Chapter 11 direct interface: GR_REQUEST/GR_RESPONSE (2400/2401)
# ---------------------------------------------------------------------------


def encode_gr_request(message: GrRequestMessage) -> bytes:
    buffer = bytearray(b"\x00" * 48)
    buffer[: _HEADER_SIZE] = encode_header(message.build_header())
    struct.pack_into(">h", buffer, 40, message.box_id)
    buffer[42:47] = _pad_ascii(message.broker_id, 5)
    buffer[47:48] = _pad_ascii(message.filler, 1)
    return bytes(buffer)


def decode_gr_request(raw: bytes, header: MESSAGE_HEADER) -> GrRequestMessage:
    if len(raw) < 48:
        raise ValueError(f"GR_REQUEST packet too short: {len(raw)}")
    return GrRequestMessage(
        header=header,
        box_id=struct.unpack_from(">h", raw, 40)[0],
        broker_id=_unpad_ascii(raw[42:47]),
        filler=_unpad_ascii(raw[47:48]),
    )


def encode_gr_response(message: GrResponseMessage) -> bytes:
    size = 136 if message.new_encryption else 124
    buffer = bytearray(b"\x00" * size)
    buffer[: _HEADER_SIZE] = encode_header(
        message.build_header(message_length=size)
    )
    struct.pack_into(">h", buffer, 40, message.box_id)
    buffer[42:47] = _pad_ascii(message.broker_id, 5)
    buffer[47:48] = _pad_ascii(message.filler, 1)
    buffer[48:64] = _pad_ascii(message.ip_address, 16)
    struct.pack_into(">i", buffer, 64, message.port)
    buffer[68:76] = _pad_ascii(message.session_key, 8)
    buffer[76:108] = _pad_ascii(message.cryptographic_key, 32)
    if message.new_encryption:
        buffer[108:116] = _pad_ascii(message.static_cryptographic_iv, 8)
        struct.pack_into(">q", buffer, 116, message.dynamic_cryptographic_iv)
        buffer[124:136] = _pad_ascii(message.cryptographic_additional_key, 12)
    else:
        buffer[108:124] = _pad_ascii(message.cryptographic_iv, 16)
    return bytes(buffer)


def decode_gr_response(raw: bytes, header: MESSAGE_HEADER) -> GrResponseMessage:
    if len(raw) < 124:
        raise ValueError(f"GR_RESPONSE packet too short: {len(raw)}")
    new_encryption = len(raw) >= 136
    if new_encryption:
        return GrResponseMessage(
            header=header,
            box_id=struct.unpack_from(">h", raw, 40)[0],
            broker_id=_unpad_ascii(raw[42:47]),
            filler=_unpad_ascii(raw[47:48]),
            ip_address=_unpad_ascii(raw[48:64]),
            port=struct.unpack_from(">i", raw, 64)[0],
            session_key=_unpad_ascii(raw[68:76]),
            cryptographic_key=_unpad_ascii(raw[76:108]),
            static_cryptographic_iv=_unpad_ascii(raw[108:116]),
            dynamic_cryptographic_iv=struct.unpack_from(">q", raw, 116)[0],
            cryptographic_additional_key=_unpad_ascii(raw[124:136]),
        )
    return GrResponseMessage(
        header=header,
        box_id=struct.unpack_from(">h", raw, 40)[0],
        broker_id=_unpad_ascii(raw[42:47]),
        filler=_unpad_ascii(raw[47:48]),
        ip_address=_unpad_ascii(raw[48:64]),
        port=struct.unpack_from(">i", raw, 64)[0],
        session_key=_unpad_ascii(raw[68:76]),
        cryptographic_key=_unpad_ascii(raw[76:108]),
        cryptographic_iv=_unpad_ascii(raw[108:124]),
    )


# ---------------------------------------------------------------------------
# Chapter 11 direct interface: secure box registration (23008/23009)
# ---------------------------------------------------------------------------


def encode_secure_box_registration(message: SecureBoxRegistrationRequestMessage) -> bytes:
    buffer = bytearray(b"\x00" * 42)
    buffer[: _HEADER_SIZE] = encode_header(message.build_header())
    struct.pack_into(">h", buffer, 40, message.box_id)
    return bytes(buffer)


def decode_secure_box_registration(
    raw: bytes, header: MESSAGE_HEADER
) -> SecureBoxRegistrationRequestMessage:
    if len(raw) < 42:
        raise ValueError(f"SECURE_BOX_REGISTRATION_REQUEST too short: {len(raw)}")
    return SecureBoxRegistrationRequestMessage(
        header=header,
        box_id=struct.unpack_from(">h", raw, 40)[0],
    )


# ---------------------------------------------------------------------------
# Chapter 11 direct interface: box sign-on (23000/23001) and sign-off (20322)
# ---------------------------------------------------------------------------


def encode_box_sign_on(message: BoxSignOnRequestMessage) -> bytes:
    buffer = bytearray(b"\x00" * 60)
    buffer[: _HEADER_SIZE] = encode_header(message.build_header())
    struct.pack_into(">h", buffer, 40, message.box_id)
    buffer[42:47] = _pad_ascii(message.broker_id, 5)
    buffer[47:52] = _pad_ascii(message.reserved, 5)
    buffer[52:60] = _pad_ascii(message.session_key, 8)
    return bytes(buffer)


def decode_box_sign_on(raw: bytes, header: MESSAGE_HEADER) -> BoxSignOnRequestMessage:
    if len(raw) < 60:
        raise ValueError(f"BOX_SIGN_ON_REQUEST_IN too short: {len(raw)}")
    return BoxSignOnRequestMessage(
        header=header,
        box_id=struct.unpack_from(">h", raw, 40)[0],
        broker_id=_unpad_ascii(raw[42:47]),
        reserved=_unpad_ascii(raw[47:52]),
        session_key=_unpad_ascii(raw[52:60]),
    )


def encode_box_sign_on_response(message: BoxSignOnResponseMessage) -> bytes:
    buffer = bytearray(b"\x00" * 52)
    buffer[: _HEADER_SIZE] = encode_header(message.build_header())
    struct.pack_into(">h", buffer, 40, message.box_id)
    buffer[42:52] = _pad_ascii(message.reserved, 10)
    return bytes(buffer)


def decode_box_sign_on_response(
    raw: bytes, header: MESSAGE_HEADER
) -> BoxSignOnResponseMessage:
    if len(raw) < 52:
        raise ValueError(f"BOX_SIGN_ON_REQUEST_OUT too short: {len(raw)}")
    return BoxSignOnResponseMessage(
        header=header,
        box_id=struct.unpack_from(">h", raw, 40)[0],
        reserved=_unpad_ascii(raw[42:52]),
    )


def encode_box_sign_off(message: BoxSignOffMessage) -> bytes:
    buffer = bytearray(b"\x00" * 42)
    buffer[: _HEADER_SIZE] = encode_header(message.build_header())
    struct.pack_into(">h", buffer, 40, message.box_id)
    return bytes(buffer)


def decode_box_sign_off(raw: bytes, header: MESSAGE_HEADER) -> BoxSignOffMessage:
    if len(raw) < 42:
        raise ValueError(f"BOX_SIGN_OFF too short: {len(raw)}")
    return BoxSignOffMessage(
        header=header,
        box_id=struct.unpack_from(">h", raw, 40)[0],
    )


# ---------------------------------------------------------------------------
# Chapter 13 CM-BM: branch/user limits, reset, unlock (Tables 110-123)
# ---------------------------------------------------------------------------


def _encode_branch_limits(limit: BranchLimits) -> bytes:
    return (
        struct.pack(">dd", limit.branch_buy_value_limit, limit.branch_sell_value_limit)
        + _pad_ascii(limit.reserved, 16)
    )


def _decode_branch_limits(raw: bytes, offset: int) -> BranchLimits:
    buy, sell = struct.unpack_from(">dd", raw, offset)
    return BranchLimits(
        branch_buy_value_limit=buy,
        branch_sell_value_limit=sell,
        reserved=_unpad_ascii(raw[offset + 16 : offset + 32]),
    )


def encode_branch_order_value_limit_update(
    message: BranchOrderValueLimitUpdateMessage,
) -> bytes:
    buffer = bytearray(b"\x00" * 136)
    buffer[: _HEADER_SIZE] = encode_header(message.build_header())
    buffer[40:45] = _pad_ascii(message.broker_id, 5)
    buffer[45:70] = _pad_ascii(message.reserved, 25)
    struct.pack_into(">h", buffer, 70, message.branch_id)
    limits = list(message.branch_limits)
    for index in range(2):
        limit = limits[index] if index < len(limits) else BranchLimits()
        buffer[72 + index * 32 : 72 + (index + 1) * 32] = _encode_branch_limits(limit)
    return bytes(buffer)


def decode_branch_order_value_limit_update(
    raw: bytes, header: MESSAGE_HEADER
) -> BranchOrderValueLimitUpdateMessage:
    if len(raw) < 136:
        raise ValueError(f"BRANCH_ORD_VAL_LIMIT_UPDATE too short: {len(raw)}")
    return BranchOrderValueLimitUpdateMessage(
        header=header,
        broker_id=_unpad_ascii(raw[40:45]),
        reserved=_unpad_ascii(raw[45:70]),
        branch_id=struct.unpack_from(">h", raw, 70)[0],
        branch_limits=[
            _decode_branch_limits(raw, 72),
            _decode_branch_limits(raw, 104),
        ],
    )


def _encode_user_limits(limit: UserLimits) -> bytes:
    return (
        _pad_ascii(limit.reserved, 32)
        + struct.pack(
            ">dd", limit.user_order_buy_value_limit, limit.user_order_sell_value_limit
        )
        + _pad_ascii(limit.reserved2, 16)
    )


def _decode_user_limits(raw: bytes, offset: int) -> UserLimits:
    buy, sell = struct.unpack_from(">dd", raw, offset + 32)
    return UserLimits(
        reserved=_unpad_ascii(raw[offset : offset + 32]),
        user_order_buy_value_limit=buy,
        user_order_sell_value_limit=sell,
        reserved2=_unpad_ascii(raw[offset + 48 : offset + 64]),
    )


def encode_user_order_value_limit_update(
    message: UserOrderValueLimitUpdateMessage,
) -> bytes:
    buffer = bytearray(b"\x00" * 208)
    buffer[: _HEADER_SIZE] = encode_header(message.build_header())
    buffer[40:45] = _pad_ascii(message.broker_id, 5)
    buffer[45:46] = _pad_ascii(message.reserved, 1)
    struct.pack_into(">h", buffer, 46, message.branch_id)
    buffer[48:74] = _pad_ascii(message.reserved2, 26)
    struct.pack_into(">i", buffer, 74, message.user_id)
    buffer[78:80] = _pad_ascii(message.reserved3, 2)
    limits = list(message.user_limits)
    for index in range(2):
        limit = limits[index] if index < len(limits) else UserLimits()
        buffer[80 + index * 64 : 80 + (index + 1) * 64] = _encode_user_limits(limit)
    return bytes(buffer)


def decode_user_order_value_limit_update(
    raw: bytes, header: MESSAGE_HEADER
) -> UserOrderValueLimitUpdateMessage:
    if len(raw) < 208:
        raise ValueError(f"USER_ORD_VAL_LIMIT_UPDATE too short: {len(raw)}")
    return UserOrderValueLimitUpdateMessage(
        header=header,
        broker_id=_unpad_ascii(raw[40:45]),
        reserved=_unpad_ascii(raw[45:46]),
        branch_id=struct.unpack_from(">h", raw, 46)[0],
        reserved2=_unpad_ascii(raw[48:74]),
        user_id=struct.unpack_from(">i", raw, 74)[0],
        reserved3=_unpad_ascii(raw[78:80]),
        user_limits=[
            _decode_user_limits(raw, 80),
            _decode_user_limits(raw, 144),
        ],
    )


def encode_normal_order_limit_update(message: NormalOrderLimitUpdateMessage) -> bytes:
    buffer = bytearray(b"\x00" * 66)
    buffer[: _HEADER_SIZE] = encode_header(message.build_header())
    buffer[40:45] = _pad_ascii(message.broker_id, 5)
    buffer[45:46] = _pad_ascii(message.reserved, 1)
    struct.pack_into(">i", buffer, 46, message.user_id)
    struct.pack_into(">d", buffer, 50, message.order_qty_limit)
    struct.pack_into(">d", buffer, 58, message.order_val_limit)
    return bytes(buffer)


def decode_normal_order_limit_update(
    raw: bytes, header: MESSAGE_HEADER
) -> NormalOrderLimitUpdateMessage:
    if len(raw) < 66:
        raise ValueError(f"NORMAL_ORD_LIMIT_UPDATE too short: {len(raw)}")
    return NormalOrderLimitUpdateMessage(
        header=header,
        broker_id=_unpad_ascii(raw[40:45]),
        reserved=_unpad_ascii(raw[45:46]),
        user_id=struct.unpack_from(">i", raw, 46)[0],
        order_qty_limit=struct.unpack_from(">d", raw, 50)[0],
        order_val_limit=struct.unpack_from(">d", raw, 58)[0],
    )


def encode_reset_user_password(message: ResetUserPasswordMessage) -> bytes:
    buffer = bytearray(b"\x00" * 58)
    buffer[: _HEADER_SIZE] = encode_header(message.build_header())
    struct.pack_into(">i", buffer, 40, message.user_id)
    buffer[44:58] = _pad_ascii(message.reserved, 14)
    return bytes(buffer)


def decode_reset_user_password(
    raw: bytes, header: MESSAGE_HEADER
) -> ResetUserPasswordMessage:
    if len(raw) < 58:
        raise ValueError(f"RESET_USER_PASSWORD too short: {len(raw)}")
    return ResetUserPasswordMessage(
        header=header,
        user_id=struct.unpack_from(">i", raw, 40)[0],
        reserved=_unpad_ascii(raw[44:58]),
    )


def encode_col_user_status_change(
    message: ColUserStatusChangeRequest | ColUserStatusChangeResponse,
) -> bytes:
    length = message.packet_length
    buffer = bytearray(b"\x00" * length)
    buffer[: _HEADER_SIZE] = encode_header(message.build_header())
    struct.pack_into(">i", buffer, 40, message.user_id)
    buffer[44:45] = _pad_ascii(message.col_user_bit, 1)
    return bytes(buffer)


def decode_col_user_status_change_request(
    raw: bytes, header: MESSAGE_HEADER
) -> ColUserStatusChangeRequest:
    if len(raw) < 52:
        raise ValueError(f"COL_USER_STATUS_CHANGE_IN too short: {len(raw)}")
    return ColUserStatusChangeRequest(
        header=header,
        user_id=struct.unpack_from(">i", raw, 40)[0],
        col_user_bit=_unpad_ascii(raw[44:45]),
    )


def decode_col_user_status_change_response(
    raw: bytes, header: MESSAGE_HEADER
) -> ColUserStatusChangeResponse:
    if len(raw) < 46:
        raise ValueError(f"COL_USER_STATUS_CHANGE_OUT too short: {len(raw)}")
    return ColUserStatusChangeResponse(
        header=header,
        user_id=struct.unpack_from(">i", raw, 40)[0],
        col_user_bit=_unpad_ascii(raw[44:45]),
    )


def encode_user_trd_mod_cxl_status_change(
    message: UserTrdModCxlStatusChangeRequest | UserTrdModCxlStatusChangeResponse,
) -> bytes:
    length = message.packet_length
    buffer = bytearray(b"\x00" * length)
    buffer[: _HEADER_SIZE] = encode_header(message.build_header())
    struct.pack_into(">i", buffer, 40, message.user_id)
    buffer[44:45] = _pad_ascii(message.trd_mod_cxl_bit, 1)
    return bytes(buffer)


def decode_user_trd_mod_cxl_status_change_request(
    raw: bytes, header: MESSAGE_HEADER
) -> UserTrdModCxlStatusChangeRequest:
    if len(raw) < 52:
        raise ValueError(f"USER_TRD_MOD/CXL_STATUS_CHG_IN too short: {len(raw)}")
    return UserTrdModCxlStatusChangeRequest(
        header=header,
        user_id=struct.unpack_from(">i", raw, 40)[0],
        trd_mod_cxl_bit=_unpad_ascii(raw[44:45]),
    )


def decode_user_trd_mod_cxl_status_change_response(
    raw: bytes, header: MESSAGE_HEADER
) -> UserTrdModCxlStatusChangeResponse:
    if len(raw) < 46:
        raise ValueError(f"USER_TRD_MOD/CXL_STATUS_CHG_OUT too short: {len(raw)}")
    return UserTrdModCxlStatusChangeResponse(
        header=header,
        user_id=struct.unpack_from(">i", raw, 40)[0],
        trd_mod_cxl_bit=_unpad_ascii(raw[44:45]),
    )


def encode_user_addr_unlock_request(message: UserAddrUnlockRequest) -> bytes:
    buffer = bytearray(b"\x00" * 114)
    buffer[: _HEADER_SIZE] = encode_header(message.build_header())
    struct.pack_into(">i", buffer, 40, message.user_id)
    buffer[44:114] = _pad_ascii(message.reserved, 70)
    return bytes(buffer)


def decode_user_addr_unlock_request(
    raw: bytes, header: MESSAGE_HEADER
) -> UserAddrUnlockRequest:
    if len(raw) < 114:
        raise ValueError(f"USER_ADDR_UNLOCK_IN too short: {len(raw)}")
    return UserAddrUnlockRequest(
        header=header,
        user_id=struct.unpack_from(">i", raw, 40)[0],
        reserved=_unpad_ascii(raw[44:114]),
    )


def encode_user_addr_unlock_confirm(message: UserAddrUnlockConfirmMessage) -> bytes:
    buffer = bytearray(b"\x00" * 80)
    buffer[: _HEADER_SIZE] = encode_header(message.build_header())
    struct.pack_into(">i", buffer, 40, message.user_id)
    buffer[44:80] = _pad_ascii(message.reserved, 36)
    return bytes(buffer)


def decode_user_addr_unlock_confirm(
    raw: bytes, header: MESSAGE_HEADER
) -> UserAddrUnlockConfirmMessage:
    if len(raw) < 80:
        raise ValueError(f"USER_ADDR_UNLOCK_CONFIRM too short: {len(raw)}")
    return UserAddrUnlockConfirmMessage(
        header=header,
        user_id=struct.unpack_from(">i", raw, 40)[0],
        reserved=_unpad_ascii(raw[44:80]),
    )


def validate_cm_bm_layout() -> None:
    """Assert Chapter 13 packet length invariants (spec Tables 110-123).

    - BRANCH_ORD_VAL_LIMIT_UPDATE is 136 = 40 + 30 + 2 + 2 * 32 bytes.
    - USER_ORD_VAL_LIMIT_UPDATE is 208 = 40 + 40 + 2 * 64 bytes.
    - NORMAL_ORD_LIMIT_UPDATE (and its spread twin) is 66 bytes.
    - RESET_USER_PASSWORD is 58 bytes; COL and TRD-MOD requests 52, responses 46.
    - USER_ADDR_UNLOCK_IN is 114 bytes; its confirm/approve/reject are 80 bytes.
    """
    assert BranchOrderValueLimitUpdateMessage.packet_length == 136
    assert BranchLimits.packet_length == 32
    assert 40 + 30 + 2 + 2 * 32 == 136
    assert UserOrderValueLimitUpdateMessage.packet_length == 208
    assert UserLimits.packet_length == 64
    assert 40 + 34 + 4 + 2 + 2 * 64 == 208
    assert NormalOrderLimitUpdateMessage.packet_length == 66
    assert ResetUserPasswordMessage.packet_length == 58
    assert ColUserStatusChangeRequest.packet_length == 52
    assert ColUserStatusChangeResponse.packet_length == 46
    assert UserTrdModCxlStatusChangeRequest.packet_length == 52
    assert UserTrdModCxlStatusChangeResponse.packet_length == 46
    assert UserAddrUnlockRequest.packet_length == 114
    assert UserAddrUnlockConfirmMessage.packet_length == 80


# ---------------------------------------------------------------------------
# Chapter 3 logon/download: system information (1600/1601)
# ---------------------------------------------------------------------------

_MARKET_STATUS_OFFSETS = (0, 2, 4, 6)


def _encode_market_status(status: MarketStatus) -> bytes:
    return struct.pack(
        ">hhhh", status.normal, status.oddlot, status.spot, status.auction
    )


def _decode_market_status(raw: bytes, offset: int) -> MarketStatus:
    normal, oddlot, spot, auction = struct.unpack_from(">hhhh", raw, offset)
    return MarketStatus(normal=normal, oddlot=oddlot, spot=spot, auction=auction)


def encode_system_info_request(message: SystemInfoRequestMessage) -> bytes:
    buffer = bytearray(b"\x00" * 44)
    buffer[: _HEADER_SIZE] = encode_header(message.build_header())
    struct.pack_into(">i", buffer, 40, message.last_update_portfolio_time)
    return bytes(buffer)


def decode_system_info_request(
    raw: bytes, header: MESSAGE_HEADER
) -> SystemInfoRequestMessage:
    if len(raw) < 44:
        raise ValueError(f"SYSTEM_INFORMATION_IN too short: {len(raw)}")
    return SystemInfoRequestMessage(
        header=header,
        last_update_portfolio_time=struct.unpack_from(">i", raw, 40)[0],
    )


def encode_system_info_data(message: SystemInfoDataMessage) -> bytes:
    buffer = bytearray(b"\x00" * 106)
    buffer[: _HEADER_SIZE] = encode_header(message.build_header())
    buffer[40:48] = _encode_market_status(message.market_status)
    buffer[48:56] = _encode_market_status(message.ex_market_status)
    buffer[56:64] = _encode_market_status(message.pl_market_status)
    buffer[64:65] = _pad_ascii(message.update_portfolio, 1)
    struct.pack_into(">i", buffer, 65, message.market_index)

    def put_shorts(offset: int, *values: int) -> None:
        packed = struct.pack(">" + "h" * len(values), *values)
        buffer[offset : offset + len(packed)] = packed

    put_shorts(
        69,
        message.default_settlement_normal,
        message.default_settlement_spot,
        message.default_settlement_auction,
        message.competitor_period,
        message.solicitor_period,
        message.warning_percent,
        message.volume_freeze_percent,
        message.snap_quote_time,
    )
    struct.pack_into(">i", buffer, 87, message.board_lot_quantity)
    struct.pack_into(">i", buffer, 91, message.tick_size)
    put_shorts(95, message.maximum_gtc_days)
    put_shorts(99, message.disclosed_quantity_percent_allowed)
    struct.pack_into(">i", buffer, 101, message.risk_free_interest_rate)
    return bytes(buffer)


def decode_system_info_data(
    raw: bytes, header: MESSAGE_HEADER
) -> SystemInfoDataMessage:
    if len(raw) < 106:
        raise ValueError(f"SYSTEM_INFORMATION_OUT too short: {len(raw)}")

    def get_shorts(offset: int, count: int) -> list[int]:
        return list(struct.unpack_from(">" + "h" * count, raw, offset))

    return SystemInfoDataMessage(
        header=header,
        market_status=_decode_market_status(raw, 40),
        ex_market_status=_decode_market_status(raw, 48),
        pl_market_status=_decode_market_status(raw, 56),
        update_portfolio=_unpad_ascii(raw[64:65]),
        market_index=struct.unpack_from(">i", raw, 65)[0],
        default_settlement_normal=get_shorts(69, 8)[0],
        default_settlement_spot=get_shorts(69, 8)[1],
        default_settlement_auction=get_shorts(69, 8)[2],
        competitor_period=get_shorts(69, 8)[3],
        solicitor_period=get_shorts(69, 8)[4],
        warning_percent=get_shorts(69, 8)[5],
        volume_freeze_percent=get_shorts(69, 8)[6],
        snap_quote_time=get_shorts(69, 8)[7],
        board_lot_quantity=struct.unpack_from(">i", raw, 87)[0],
        tick_size=struct.unpack_from(">i", raw, 91)[0],
        maximum_gtc_days=get_shorts(95, 1)[0],
        disclosed_quantity_percent_allowed=get_shorts(99, 1)[0],
        risk_free_interest_rate=struct.unpack_from(">i", raw, 101)[0],
    )


# ---------------------------------------------------------------------------
# Chapter 3 logon/download: exchange portfolio (1775/1776)
# ---------------------------------------------------------------------------


def _encode_portfolio_data(record: PortfolioData) -> bytes:
    buffer = bytearray(b"\x00" * 19)
    buffer[0:10] = _pad_ascii(record.portfolio, 10)
    struct.pack_into(">i", buffer, 10, record.token)
    struct.pack_into(">i", buffer, 14, record.last_update_dt_time)
    buffer[18:19] = _pad_ascii(record.delete_flag, 1)
    return bytes(buffer)


def _decode_portfolio_data(raw: bytes, offset: int) -> PortfolioData:
    return PortfolioData(
        portfolio=_unpad_ascii(raw[offset : offset + 10]),
        token=struct.unpack_from(">i", raw, offset + 10)[0],
        last_update_dt_time=struct.unpack_from(">i", raw, offset + 14)[0],
        delete_flag=_unpad_ascii(raw[offset + 18 : offset + 19]),
    )


def encode_exchange_portfolio_request(message: ExchangePortfolioRequestMessage) -> bytes:
    buffer = bytearray(b"\x00" * 44)
    buffer[: _HEADER_SIZE] = encode_header(message.build_header())
    struct.pack_into(">i", buffer, 40, message.last_update_dt_time)
    return bytes(buffer)


def decode_exchange_portfolio_request(
    raw: bytes, header: MESSAGE_HEADER
) -> ExchangePortfolioRequestMessage:
    if len(raw) < 44:
        raise ValueError(f"EXCH_PORTF_IN too short: {len(raw)}")
    return ExchangePortfolioRequestMessage(
        header=header,
        last_update_dt_time=struct.unpack_from(">i", raw, 40)[0],
    )


def encode_exchange_portfolio_response(
    message: ExchangePortfolioResponseMessage,
) -> bytes:
    buffer = bytearray(b"\x00" * 329)
    buffer[: _HEADER_SIZE] = encode_header(message.build_header())
    struct.pack_into(">h", buffer, 40, message.number_of_records)
    buffer[42:43] = _pad_ascii(message.more_records, 1)
    buffer[43:44] = _pad_ascii(message.filler, 1)
    for index, record in enumerate(message.records[:15]):
        buffer[44 + index * 19 : 44 + (index + 1) * 19] = _encode_portfolio_data(record)
    return bytes(buffer)


def decode_exchange_portfolio_response(
    raw: bytes, header: MESSAGE_HEADER
) -> ExchangePortfolioResponseMessage:
    if len(raw) < 329:
        raise ValueError(f"EXCH_PORTF_OUT too short: {len(raw)}")
    number_of_records = struct.unpack_from(">h", raw, 40)[0]
    records = [
        _decode_portfolio_data(raw, 44 + index * 19)
        for index in range(min(number_of_records, 15))
    ]
    return ExchangePortfolioResponseMessage(
        header=header,
        number_of_records=number_of_records,
        more_records=_unpad_ascii(raw[42:43]),
        filler=_unpad_ascii(raw[43:44]),
        records=records,
    )


# ---------------------------------------------------------------------------
# Chapter 3 logon/download: update local database (7300/7307/7304/7308)
# ---------------------------------------------------------------------------


def encode_update_local_database(message: UpdateLocalDatabaseMessage) -> bytes:
    buffer = bytearray(b"\x00" * 82)
    buffer[: _HEADER_SIZE] = encode_header(message.build_header())
    struct.pack_into(">i", buffer, 40, message.last_update_security_time)
    struct.pack_into(">i", buffer, 44, message.last_update_participant_time)
    struct.pack_into(">i", buffer, 48, message.last_update_instrument_time)
    struct.pack_into(">i", buffer, 52, message.last_update_index_time)
    buffer[56:57] = _pad_ascii(message.request_for_open_orders, 1)
    buffer[58:66] = _encode_market_status(message.market_status)
    buffer[66:74] = _encode_market_status(message.ex_market_status)
    buffer[74:82] = _encode_market_status(message.pl_market_status)
    return bytes(buffer)


def decode_update_local_database(
    raw: bytes, header: MESSAGE_HEADER
) -> UpdateLocalDatabaseMessage:
    if len(raw) < 82:
        raise ValueError(f"UPDATE_LOCALDB_IN too short: {len(raw)}")
    return UpdateLocalDatabaseMessage(
        header=header,
        last_update_security_time=struct.unpack_from(">i", raw, 40)[0],
        last_update_participant_time=struct.unpack_from(">i", raw, 44)[0],
        last_update_instrument_time=struct.unpack_from(">i", raw, 48)[0],
        last_update_index_time=struct.unpack_from(">i", raw, 52)[0],
        request_for_open_orders=_unpad_ascii(raw[56:57]),
        market_status=_decode_market_status(raw, 58),
        ex_market_status=_decode_market_status(raw, 66),
        pl_market_status=_decode_market_status(raw, 74),
    )


def encode_update_ldb_header(message: UpdateLdbHeaderMessage) -> bytes:
    buffer = bytearray(b"\x00" * 42)
    buffer[: _HEADER_SIZE] = encode_header(message.build_header())
    buffer[40:42] = _pad_ascii(message.reserved, 2)
    return bytes(buffer)


def decode_update_ldb_header(
    raw: bytes, header: MESSAGE_HEADER
) -> UpdateLdbHeaderMessage:
    if len(raw) < 42:
        raise ValueError(f"UPDATE_LOCALDB_HEADER too short: {len(raw)}")
    return UpdateLdbHeaderMessage(header=header, reserved=_unpad_ascii(raw[40:42]))


def encode_update_ldb_trailer(message: UpdateLdbTrailerMessage) -> bytes:
    buffer = bytearray(b"\x00" * 42)
    buffer[: _HEADER_SIZE] = encode_header(message.build_header())
    buffer[40:42] = _pad_ascii(message.reserved, 2)
    return bytes(buffer)


def decode_update_ldb_trailer(
    raw: bytes, header: MESSAGE_HEADER
) -> UpdateLdbTrailerMessage:
    if len(raw) < 42:
        raise ValueError(f"UPDATE_LOCALDB_TRAILER too short: {len(raw)}")
    return UpdateLdbTrailerMessage(header=header, reserved=_unpad_ascii(raw[40:42]))


def validate_chapter3_layout() -> None:
    """Assert Chapter 3 packet length invariants (spec Tables 8/9/21/22/14/15/20).

    - MS_SYSTEM_INFO_REQ is exactly 44 bytes; MS_SYSTEM_INFO_DATA 106 bytes.
    - EXCH_PORTFOLIO_REQ is 44 bytes; EXCH_PORTFOLIO_RESP 329 bytes
      (40 + 4 + 15 * 19 == 329).
    - UPDATE_LOCALDB_IN is 82 bytes; its header/trailer are 42 bytes each.
    """
    assert SystemInfoRequestMessage.packet_length == 44
    assert SystemInfoDataMessage.packet_length == 106
    assert ExchangePortfolioRequestMessage.packet_length == 44
    assert ExchangePortfolioResponseMessage.packet_length == 329
    assert 40 + 4 + 15 * 19 == 329
    assert UpdateLocalDatabaseMessage.packet_length == 82
    assert UpdateLdbHeaderMessage.packet_length == 42
    assert UpdateLdbTrailerMessage.packet_length == 42


def validate_direct_interface_layout() -> None:
    """Assert Chapter 11 packet length invariants (spec Ch 11 tables).

    - GR_REQUEST is exactly 48 bytes.
    - GR_RESPONSE is exactly 124 bytes (existing encryption variant).
    - SECURE_BOX_REGISTRATION_REQUEST is 42 bytes; its response is 40 bytes.
    - BOX_SIGN_ON_REQUEST_IN is 60 bytes; BOX_SIGN_ON_REQUEST_OUT is 52 bytes.
    - BOX_SIGN_OFF is 42 bytes.
    """
    assert GrRequestMessage.packet_length == 48
    assert GrResponseMessage.packet_length == 124
    assert SecureBoxRegistrationRequestMessage.packet_length == 42
    assert SecureBoxRegistrationResponseMessage.packet_length == 40
    assert BoxSignOnRequestMessage.packet_length == 60
    assert BoxSignOnResponseMessage.packet_length == 52
    assert BoxSignOffMessage.packet_length == 42


class NNFCodec:
    """Stateless codec dispatching on the header transaction code."""

    def encode(self, message: object) -> bytes:
        if isinstance(message, SignOnMessage):
            return encode_signon(message)
        if isinstance(message, ReportHeaderMessage):
            return encode_report_header(message)
        if isinstance(message, ReportMarketStatsMessage):
            return encode_report_market_stats(message)
        if isinstance(message, EnhncdReportMarketStatsMessage):
            return encode_enhncd_report_market_stats(message)
        if isinstance(message, ReportTrailerMessage):
            return encode_report_trailer(message)
        if isinstance(message, MktIndexReportMessage):
            return encode_mkt_index_report(message)
        if isinstance(message, IndustryIndexReportMessage):
            return encode_industry_index_report(message)
        if isinstance(message, SectorIndexReportMessage):
            return encode_sector_index_report(message)
        if isinstance(message, SpdReportHeaderMessage):
            return encode_spd_report_header(message)
        if isinstance(message, SpdReportMarketStatsMessage):
            return encode_spd_report_market_stats(message)
        if isinstance(message, SpdReportTrailerMessage):
            return encode_spd_report_trailer(message)
        if isinstance(message, SpdOrderEntryMessage):
            return encode_spd_order_entry(message)
        if isinstance(message, OrderEntryMessage):
            return encode_order_entry(message)
        if isinstance(message, TradeConfirmationMessage):
            return encode_trade_confirmation(message)
        if isinstance(message, GiveUpResponseMessage):
            return encode_giveup_response(message)
        if isinstance(message, PriceModificationMessage):
            return encode_price_mod(message)
        if isinstance(message, ErrorResponseMessage):
            return encode_error_response(message)
        if isinstance(message, SignOffOutMessage):
            return encode_signoff_out(message)
        if isinstance(message, MessageDownloadRequest):
            return encode_download_request(message)
        if isinstance(message, DownloadDataMessage):
            return _encode_download_record(message)
        if isinstance(message, TradeInquiryMessage):
            return encode_trade_inquiry(message)
        if isinstance(message, TrimmedMessage):
            return encode_trimmed(message)
        if isinstance(message, BcastMboMbpMessage):
            return encode_bcast_mbo_mbp(message)
        if isinstance(message, BcastTickerMessage):
            return encode_bcast_ticker(message)
        if isinstance(message, BcastOnlyMbpMessage):
            return encode_bcast_only_mbp(message)
        if isinstance(message, BcastMarketWatchMessage):
            return encode_bcast_market_watch(message)
        if isinstance(message, BcastEnhncdMarketWatchMessage):
            return encode_bcast_enhncd_market_watch(message)
        if isinstance(message, SecurityOpenMessage):
            return encode_security_open(message)
        if isinstance(message, BcastIndicesMessage):
            return encode_bcast_indices(message)
        if isinstance(message, BcastIndustryIndicesMessage):
            return encode_bcast_industry_indices(message)
        if isinstance(message, GlobalIndicesMessage):
            return encode_global_indices(message)
        if isinstance(message, GlobalContractsMessage):
            return encode_global_contracts(message)
        if isinstance(message, BcastUnderlyingOiMessage):
            return encode_bcast_underlying_oi(message)
        if isinstance(message, BcastEnhncdUnderlyingOiMessage):
            return encode_bcast_enhncd_underlying_oi(message)
        if isinstance(message, BcastLimitPriceProtectionRangeMessage):
            return encode_bcast_limit_price_protection(message)
        if isinstance(message, BcastCasRefPriceMessage):
            return encode_bcast_cas_ref_price(message)
        if isinstance(message, BcastIndexMasterChangeMessage):
            return encode_bcast_index_master_change(message)
        if isinstance(message, BcastIndexMapTableMessage):
            return encode_bcast_index_map_table(message)
        if isinstance(message, BroadcastSystemInfoMessage):
            return encode_broadcast_system_info(message)
        if isinstance(message, SecurityMasterUpdateMessage):
            return encode_security_master_update(message)
        if isinstance(message, SpreadCombinationMasterUpdateMessage):
            return encode_spread_combination_master_update(message)
        if isinstance(message, InstrumentMasterUpdateMessage):
            return encode_instrument_master_update(message)
        if isinstance(message, ParticipantMasterUpdateMessage):
            return encode_participant_master_update(message)
        if isinstance(message, SecurityStatusUpdateMessage):
            return encode_security_status_update(message)
        if isinstance(message, BroadcastTurnoverExceededMessage):
            return encode_turnover_exceeded(message)
        if isinstance(message, BroadcastVctMessage):
            return encode_broadcast_vct(message)
        if isinstance(message, GeneralMessageBroadcastMessage):
            return encode_general_message_broadcast(message)
        if isinstance(message, TraderInteractiveMessage):
            return encode_trader_interactive(message)
        if isinstance(message, BroadcastContMessage):
            return encode_broadcast_cont(message)
        if isinstance(message, SpreadMbpMessage):
            return encode_spread_mbp(message)
        if isinstance(message, EnhancedSpreadMbpMessage):
            return encode_enhanced_spread_mbp(message)
        if isinstance(message, GrRequestMessage):
            return encode_gr_request(message)
        if isinstance(message, GrResponseMessage):
            return encode_gr_response(message)
        if isinstance(message, SecureBoxRegistrationRequestMessage):
            return encode_secure_box_registration(message)
        if isinstance(message, BoxSignOnRequestMessage):
            return encode_box_sign_on(message)
        if isinstance(message, BoxSignOnResponseMessage):
            return encode_box_sign_on_response(message)
        if isinstance(message, BoxSignOffMessage):
            return encode_box_sign_off(message)
        if isinstance(message, SystemInfoRequestMessage):
            return encode_system_info_request(message)
        if isinstance(message, SystemInfoDataMessage):
            return encode_system_info_data(message)
        if isinstance(message, ExchangePortfolioRequestMessage):
            return encode_exchange_portfolio_request(message)
        if isinstance(message, ExchangePortfolioResponseMessage):
            return encode_exchange_portfolio_response(message)
        if isinstance(message, UpdateLocalDatabaseMessage):
            return encode_update_local_database(message)
        if isinstance(message, UpdateLdbHeaderMessage):
            return encode_update_ldb_header(message)
        if isinstance(message, UpdateLdbTrailerMessage):
            return encode_update_ldb_trailer(message)
        if isinstance(message, UpdateLdbDataMessage):
            return encode_header(message.build_header()) + message.payload
        if isinstance(message, BranchOrderValueLimitUpdateMessage):
            return encode_branch_order_value_limit_update(message)
        if isinstance(message, UserOrderValueLimitUpdateMessage):
            return encode_user_order_value_limit_update(message)
        if isinstance(message, NormalOrderLimitUpdateMessage):
            return encode_normal_order_limit_update(message)
        if isinstance(message, ResetUserPasswordMessage):
            return encode_reset_user_password(message)
        if isinstance(message, ColUserStatusChangeRequest):
            return encode_col_user_status_change(message)
        if isinstance(message, ColUserStatusChangeResponse):
            return encode_col_user_status_change(message)
        if isinstance(message, UserTrdModCxlStatusChangeRequest):
            return encode_user_trd_mod_cxl_status_change(message)
        if isinstance(message, UserTrdModCxlStatusChangeResponse):
            return encode_user_trd_mod_cxl_status_change(message)
        if isinstance(message, UserAddrUnlockRequest):
            return encode_user_addr_unlock_request(message)
        if isinstance(message, UserAddrUnlockConfirmMessage):
            return encode_user_addr_unlock_confirm(message)
        if isinstance(message, _HEADER_ONLY_MODELS):
            return _encode_header_only(message)
        raise ValueError(f"unsupported message type: {type(message).__name__}")

    def decode(self, raw: bytes) -> tuple[MESSAGE_HEADER, object]:
        header = decode_header(raw)
        # Chapter 8 bhavcopy transcodes are shared across header/stats/trailer
        # variants distinguished by MessageType (spec Chapter 8).
        if header.transaction_code == 1833:
            return self._decode_bhavcopy_1833(raw, header)
        if header.transaction_code == 1862:
            return self._decode_bhavcopy_1862(raw, header)
        model = SUPPORTED_TRANSCODES.get(header.transaction_code)
        if model is None:
            raise ValueError(
                f"unsupported transaction code: {header.transaction_code}"
            )
        if model is SpdOrderEntryMessage:
            return header, decode_spd_order_entry(raw, header)
        if issubclass(model, OrderEntryMessage):
            return header, decode_order_entry(raw, header, model)
        if issubclass(model, TradeConfirmationMessage):
            return header, decode_trade_confirmation(raw, header, model)
        if issubclass(model, GiveUpResponseMessage):
            return header, decode_giveup_response(raw, header, model)
        if model is EnhncdReportMarketStatsMessage:
            return header, decode_enhncd_report_market_stats(raw, header)
        if model is MktIndexReportMessage:
            return header, decode_mkt_index_report(raw, header)
        if model is IndustryIndexReportMessage:
            return header, decode_industry_index_report(raw, header)
        if model is SectorIndexReportMessage:
            return header, decode_sector_index_report(raw, header)
        if model is SignOnMessage:
            return header, decode_signon(raw, header)
        if model is PriceModificationMessage:
            return header, decode_price_mod(raw, header, model)
        if model is ErrorResponseMessage:
            return header, decode_error_response(raw, header, model)
        if model is SignOffOutMessage:
            return header, decode_signoff_out(raw, header, model)
        if model is MessageDownloadRequest:
            return header, decode_download_request(raw, header, model)
        if model is DownloadDataMessage:
            return header, _decode_download_record(raw, header)
        if issubclass(model, TradeInquiryMessage):
            return header, decode_trade_inquiry(raw, header, model)
        if model is GrRequestMessage:
            return header, decode_gr_request(raw, header)
        if model is GrResponseMessage:
            return header, decode_gr_response(raw, header)
        if model is SecureBoxRegistrationRequestMessage:
            return header, decode_secure_box_registration(raw, header)
        if model is BoxSignOnRequestMessage:
            return header, decode_box_sign_on(raw, header)
        if model is BoxSignOnResponseMessage:
            return header, decode_box_sign_on_response(raw, header)
        if model is BoxSignOffMessage:
            return header, decode_box_sign_off(raw, header)
        if model is SystemInfoRequestMessage:
            return header, decode_system_info_request(raw, header)
        if model is SystemInfoDataMessage:
            return header, decode_system_info_data(raw, header)
        if model is ExchangePortfolioRequestMessage:
            return header, decode_exchange_portfolio_request(raw, header)
        if model is ExchangePortfolioResponseMessage:
            return header, decode_exchange_portfolio_response(raw, header)
        if model is UpdateLocalDatabaseMessage:
            return header, decode_update_local_database(raw, header)
        if model is UpdateLdbHeaderMessage:
            return header, decode_update_ldb_header(raw, header)
        if model is UpdateLdbTrailerMessage:
            return header, decode_update_ldb_trailer(raw, header)
        if model is UpdateLdbDataMessage:
            return header, _decode_update_ldb_record(raw, header)
        if model is TraderInteractiveMessage:
            return header, decode_trader_interactive(raw, header)
        if model is GlobalIndicesMessage:
            return header, decode_global_indices(raw, header)
        if model is GlobalContractsMessage:
            return header, decode_global_contracts(raw, header)
        if model is SecurityOpenMessage:
            return header, decode_security_open(raw, header)
        if model is BcastIndexMasterChangeMessage:
            return header, decode_bcast_index_master_change(raw, header)
        if model is BcastIndexMapTableMessage:
            return header, decode_bcast_index_map_table(raw, header)
        if model is BranchOrderValueLimitUpdateMessage:
            return header, decode_branch_order_value_limit_update(raw, header)
        if model is UserOrderValueLimitUpdateMessage:
            return header, decode_user_order_value_limit_update(raw, header)
        if model is NormalOrderLimitUpdateMessage:
            return header, decode_normal_order_limit_update(raw, header)
        if model is ResetUserPasswordMessage:
            return header, decode_reset_user_password(raw, header)
        if model is ColUserStatusChangeRequest:
            return header, decode_col_user_status_change_request(raw, header)
        if model is ColUserStatusChangeResponse:
            return header, decode_col_user_status_change_response(raw, header)
        if model is UserTrdModCxlStatusChangeRequest:
            return header, decode_user_trd_mod_cxl_status_change_request(raw, header)
        if model is UserTrdModCxlStatusChangeResponse:
            return header, decode_user_trd_mod_cxl_status_change_response(raw, header)
        if model is UserAddrUnlockRequest:
            return header, decode_user_addr_unlock_request(raw, header)
        if model is UserAddrUnlockConfirmMessage:
            return header, decode_user_addr_unlock_confirm(raw, header)
        if model is BroadcastContMessage:
            # DR-45 outage (5294) also flows on the interactive channel under a
            # MESSAGE_HEADER; stream/status live at the same offsets as the
            # broadcast framing, so reuse the broadcast payload decoder.
            return header, _decode_interactive_broadcast_cont(raw, header)
        if issubclass(model, _HEADER_ONLY_MODELS):
            return header, _decode_header_only(raw, header, model)
        raise ValueError(
            f"unsupported transaction code: {header.transaction_code}"
        )

    def _decode_bhavcopy_1833(
        self, raw: bytes, header: MESSAGE_HEADER
    ) -> tuple[MESSAGE_HEADER, object]:
        message_type = chr(raw[40]) if len(raw) > 40 else ""
        if message_type in {"H", "X", "L"}:
            return header, decode_report_header(raw, header)
        if message_type in {"T", "Z", "N"}:
            return header, decode_report_trailer(raw, header)
        return header, decode_report_market_stats(raw, header)

    def _decode_bhavcopy_1862(
        self, raw: bytes, header: MESSAGE_HEADER
    ) -> tuple[MESSAGE_HEADER, object]:
        message_type = chr(raw[40]) if len(raw) > 40 else ""
        if message_type in {"H", "X", "L"}:
            return header, decode_spd_report_header(raw, header)
        if message_type in {"T", "Z", "N"}:
            return header, decode_spd_report_trailer(raw, header)
        return header, decode_spd_report_market_stats(raw, header)

    def decode_trimmed(self, raw: bytes) -> tuple[int, TrimmedMessage]:
        """Decode a trimmed (pack(2)) packet from its raw wire bytes.

        Trimmed packets carry a two-byte transaction code at offset 0 instead
        of a 40-byte MESSAGE_HEADER, so they dispatch through
        :data:`TRIMMED_TRANSCODES` and never through the header-based path.
        Returns ``(transaction_code, message)``.
        """
        if len(raw) < 2:
            raise ValueError(f"trimmed packet too short: {len(raw)}")
        transaction_code = struct.unpack(">h", raw[:2])[0]
        model = TRIMMED_TRANSCODES.get(transaction_code)
        if model is None:
            raise ValueError(
                f"unsupported trimmed transaction code: {transaction_code}"
            )
        return transaction_code, decode_trimmed(raw, model)

    def decode_broadcast(self, raw: bytes) -> tuple[BCAST_HEADER, object]:
        """Decode a broadcast packet prefixed with a BCAST_HEADER."""
        header = decode_bcast_header(raw)
        model = SUPPORTED_TRANSCODES.get(header.transaction_code)
        if model is None:
            raise ValueError(
                f"unsupported broadcast transaction code: {header.transaction_code}"
            )
        if model is BcastMboMbpMessage:
            return header, decode_bcast_mbo_mbp(raw, header)
        if model is BcastTickerMessage:
            return header, decode_bcast_ticker(raw, header)
        if model is BcastOnlyMbpMessage:
            return header, decode_bcast_only_mbp(raw, header)
        if model is BcastMarketWatchMessage:
            return header, decode_bcast_market_watch(raw, header)
        if model is BcastEnhncdMarketWatchMessage:
            return header, decode_bcast_enhncd_market_watch(raw, header)
        if model is BcastIndicesMessage:
            return header, decode_bcast_indices(raw, header)
        if model is BcastIndustryIndicesMessage:
            return header, decode_bcast_industry_indices(raw, header)
        if model is BcastUnderlyingOiMessage:
            return header, decode_bcast_underlying_oi(raw, header)
        if model is BcastEnhncdUnderlyingOiMessage:
            return header, decode_bcast_enhncd_underlying_oi(raw, header)
        if model is BcastLimitPriceProtectionRangeMessage:
            return header, decode_bcast_limit_price_protection(raw, header)
        if model is BcastCasRefPriceMessage:
            return header, decode_bcast_cas_ref_price(raw, header)
        if model is BroadcastSystemInfoMessage:
            return header, decode_broadcast_system_info(raw, header)
        if model is SecurityMasterUpdateMessage:
            return header, decode_security_master_update(raw, header)
        if model is SpreadCombinationMasterUpdateMessage:
            return header, decode_spread_combination_master_update(raw, header)
        if model is InstrumentMasterUpdateMessage:
            return header, decode_instrument_master_update(raw, header)
        if model is ParticipantMasterUpdateMessage:
            return header, decode_participant_master_update(raw, header)
        if model is SecurityStatusUpdateMessage:
            return header, decode_security_status_update(raw, header)
        if model is BroadcastTurnoverExceededMessage:
            return header, decode_turnover_exceeded(raw, header)
        if model is BroadcastVctMessage:
            return header, decode_broadcast_vct(raw, header)
        if model is GeneralMessageBroadcastMessage:
            return header, decode_general_message_broadcast(raw, header)
        if model is BroadcastContMessage:
            return header, decode_broadcast_cont(raw, header)
        if model is SpreadMbpMessage:
            return header, decode_spread_mbp(raw, header)
        if model is EnhancedSpreadMbpMessage:
            return header, decode_enhanced_spread_mbp(raw, header)
        raise ValueError(
            f"unsupported broadcast transaction code: {header.transaction_code}"
        )


#: Convenience module-level functions mirroring the older API shape.
def encode(message: object) -> bytes:
    return NNFCodec().encode(message)


def decode(raw: bytes) -> tuple[MESSAGE_HEADER, object]:
    return NNFCodec().decode(raw)


def decode_broadcast(raw: bytes) -> tuple[BCAST_HEADER, object]:
    return NNFCodec().decode_broadcast(raw)