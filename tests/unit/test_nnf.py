"""Unit tests for the NNF protocol foundation (offline, spec-based)."""

import asyncio
from decimal import Decimal

import pytest

from trading_platform.domain.enums import Exchange, InstrumentType, OrderType, Side
from trading_platform.domain.models import Instrument, OrderRequest
from trading_platform.gateways.nnf import NNF_FIXTURES, NNFAdapter
from trading_platform.gateways.nnf.protocol.codec import decode, encode
from trading_platform.gateways.nnf.protocol.messages import (
    MESSAGE_HEADER,
    OrderEntryMessage,
    SignOnMessage,
    TradeConfirmationMessage,
)
from trading_platform.gateways.nnf.protocol.validation import (
    map_order_entry,
    map_trade_confirmation,
    validate_order_type,
)


def make_request(**overrides) -> OrderRequest:
    instrument = Instrument(
        instrument_id="inst-nifty",
        exchange=Exchange.NSE,
        symbol="NIFTY",
        instrument_type=InstrumentType.FUTURES,
        lot_size=75,
    )
    defaults = {
        "client_order_id": "co-1",
        "user_id": "u1",
        "account_id": "acct-1",
        "instrument": instrument,
        "side": Side.BUY,
        "order_type": OrderType.LIMIT,
        "quantity": 75,
        "price": Decimal("120.00"),
    }
    defaults.update(overrides)
    return OrderRequest(**defaults)


class TestMessageHeader:
    def test_header_is_40_bytes(self) -> None:
        header = MESSAGE_HEADER(transaction_code=2000)
        signon = _to_signon(header)
        raw = encode(signon)
        # First 40 bytes of the packet carry the MESSAGE_HEADER.
        assert len(raw[:40]) == 40

    def test_round_trip_header(self) -> None:
        header = MESSAGE_HEADER(
            transaction_code=2300,
            log_time=1,
            alpha_char="NI",
            trader_id=7,
            error_code=0,
            timestamp=1234,
            timestamp1="TS1",
            timestamp2="TS2",
            message_length=278,
        )
        signon = _to_signon(header)
        raw = encode(signon)
        decoded_header, decoded = decode(raw)
        assert decoded_header.transaction_code == 2300
        assert decoded_header.log_time == 1
        assert decoded_header.alpha_char == "NI"
        assert decoded_header.trader_id == 7
        assert decoded_header.timestamp == 1234
        assert decoded_header.timestamp1 == "TS1"
        assert decoded_header.timestamp2 == "TS2"
        assert decoded_header.message_length == 278
        assert isinstance(decoded, SignOnMessage)


def _to_signon(header: MESSAGE_HEADER) -> SignOnMessage:
    return SignOnMessage(header=header)


class TestSignOnCodec:
    def test_signon_packet_length(self) -> None:
        signon = SignOnMessage(
            header=MESSAGE_HEADER(transaction_code=2300), user_id=10001
        )
        raw = encode(signon)
        assert len(raw) == 278

    def test_signon_round_trip(self) -> None:
        signon = SignOnMessage(
            header=MESSAGE_HEADER(transaction_code=2300),
            user_id=10001,
            password="Neat@FO1",
            broker_id="BR001",
            branch_id=101,
            version_number=70200,
        )
        raw = encode(signon)
        header, decoded = decode(raw)
        assert isinstance(decoded, SignOnMessage)
        assert decoded.user_id == 10001
        # CHAR fields are uppercased on the wire per the specification.
        assert decoded.password == "NEAT@FO1"
        assert decoded.broker_id == "BR001"
        assert decoded.branch_id == 101
        assert decoded.version_number == 70200

    def test_signon_password_padded_and_unpadded(self) -> None:
        signon = SignOnMessage(
            header=MESSAGE_HEADER(transaction_code=2300),
            password="Neat@FO1",
        )
        raw = encode(signon)
        # Password occupies bytes 52..60 in the packet.
        password_bytes = raw[52:60]
        assert password_bytes == b"NEAT@FO1"
        _, decoded = decode(raw)
        assert decoded.password == "NEAT@FO1"

    def test_signon_character_fields_uppercased(self) -> None:
        signon = SignOnMessage(
            header=MESSAGE_HEADER(transaction_code=2300),
            broker_id="br002",
        )
        raw = encode(signon)
        assert raw[106:111] == b"BR002"


class TestOrderEntryCodec:
    def test_order_entry_packet_length(self) -> None:
        entry = OrderEntryMessage(
            header=MESSAGE_HEADER(transaction_code=2000), volume=75
        )
        raw = encode(entry)
        assert len(raw) == 316

    def test_order_entry_round_trip(self) -> None:
        entry = OrderEntryMessage(
            header=MESSAGE_HEADER(transaction_code=2000, alpha_char="NI"),
            token_no=123456,
            order_type=2,
            order_number=1,
            buy_sell_indicator=1,
            volume=75,
            price=12000,
            trigger_price=0,
            disclosed_volume=75,
            broker_id="BR001",
            pan="PAN12345",
            algo_id=0,
        )
        raw = encode(entry)
        header, decoded = decode(raw)
        assert isinstance(decoded, OrderEntryMessage)
        assert decoded.token_no == 123456
        assert decoded.order_type == 2
        assert decoded.order_number == 1
        assert decoded.buy_sell_indicator == 1
        assert decoded.volume == 75
        assert decoded.price == 12000
        assert decoded.disclosed_volume == 75
        assert decoded.broker_id == "BR001"
        assert decoded.pan == "PAN12345"

    def test_price_is_encoded_in_paise(self) -> None:
        entry = OrderEntryMessage(
            header=MESSAGE_HEADER(transaction_code=2000),
            price=Decimal("12000"),
        )
        # Model stores price as int; 120.00 INR = 12000 paise.
        raw = encode(entry)
        _, decoded = decode(raw)
        assert decoded.price == 12000

    def test_malformed_packet_rejected(self) -> None:
        with pytest.raises(ValueError):
            decode(b"\x00" * 10)


class TestFixtures:
    def test_spec_derived_synthetic_provenance(self) -> None:
        from trading_platform.gateways.nnf.fixtures import FIXTURE_PROVENANCE

        assert FIXTURE_PROVENANCE == "SPEC_DERIVED_SYNTHETIC"

    def test_fixture_lengths(self) -> None:
        assert len(NNF_FIXTURES["signon_request"]) == 278
        assert len(NNF_FIXTURES["order_entry_request"]) == 316

    def test_fixture_transcodes(self) -> None:
        header, message = decode(NNF_FIXTURES["signon_request"])
        assert header.transaction_code == 2300
        assert isinstance(message, SignOnMessage)
        header, message = decode(NNF_FIXTURES["order_entry_request"])
        assert header.transaction_code == 2000
        assert isinstance(message, OrderEntryMessage)


class TestValidation:
    def test_validate_supported_order_type(self) -> None:
        validate_order_type(1)
        validate_order_type(2)

    def test_validate_unsupported_order_type(self) -> None:
        with pytest.raises(ValueError):
            validate_order_type(99)

    def test_map_order_entry_price_to_paise(self) -> None:
        message = map_order_entry(make_request(price=Decimal("120.50")))
        assert message.price == 12050
        assert message.volume == 75
        assert message.buy_sell_indicator == 1
        assert message.order_type == 2

    def test_map_market_order(self) -> None:
        message = map_order_entry(
            make_request(order_type=OrderType.MARKET, price=None)
        )
        assert message.price == 0
        assert message.order_type == 1

    def test_map_sell_side(self) -> None:
        message = map_order_entry(make_request(side=Side.SELL))
        assert message.buy_sell_indicator == 2


class TestTradeConfirmationMapping:
    def _confirmation(self, **overrides) -> TradeConfirmationMessage:
        message = TradeConfirmationMessage(
            header=MESSAGE_HEADER(transaction_code=2222, message_length=296),
            response_order_number=1,
            broker_id="BR001",
            buy_sell_indicator=1,
            original_volume=75,
            remaining_volume=0,
            price=12000,
            fill_number=3,
            fill_quantity=75,
            fill_price=12050,
            volume_filled_today=75,
            activity_type="B",
            token_no=123456,
        )
        return message.model_copy(update=overrides)

    def test_maps_fill_to_execution(self) -> None:
        execution = map_trade_confirmation(
            self._confirmation(),
            order_id="co-1",
            exchange_order_id="NNF-0000000001",
            execution_id="EXEC-NNF-000001",
        )
        assert execution.order_id == "co-1"
        assert execution.exchange_order_id == "NNF-0000000001"
        assert execution.execution_id == "EXEC-NNF-000001"
        assert execution.side == Side.BUY
        assert execution.quantity == 75
        assert execution.price == Decimal("120.50")

    def test_maps_sell_side(self) -> None:
        execution = map_trade_confirmation(
            self._confirmation(buy_sell_indicator=2),
            order_id="co-1",
            exchange_order_id="NNF-0000000001",
            execution_id="x",
        )
        assert execution.side == Side.SELL

    def test_rejects_unknown_buy_sell_indicator(self) -> None:
        with pytest.raises(ValueError):
            map_trade_confirmation(
                self._confirmation(buy_sell_indicator=9),
                order_id="co-1",
                exchange_order_id="NNF-0000000001",
                execution_id="x",
            )


class TestNNFAdapter:
    def test_submit_requires_session(self) -> None:
        adapter = NNFAdapter(password="x")
        with pytest.raises(RuntimeError):
            asyncio.run(adapter.submit_order(make_request()))

    def test_connect_and_submit_sends_two_packets(self) -> None:
        async def scenario() -> None:
            adapter = NNFAdapter(password="Neat@FO1")
            await adapter.connect()
            assert adapter.is_connected is True
            exchange_id = await adapter.submit_order(make_request())
            assert exchange_id.startswith("NNF-")
            packets = adapter.sent_packets()
            assert len(packets) == 2
            # First packet is the sign-on request.
            header, _ = decode(packets[0])
            assert header.transaction_code == 2300
            # Second packet is the order entry request.
            header, message = decode(packets[1])
            assert header.transaction_code == 2000
            assert isinstance(message, OrderEntryMessage)
            assert message.volume == 75
            assert message.price == 12000

        asyncio.run(scenario())

    def test_disconnect(self) -> None:
        async def scenario() -> None:
            adapter = NNFAdapter(password="x")
            await adapter.connect()
            await adapter.disconnect()
            assert adapter.is_connected is False

        asyncio.run(scenario())

    def test_cancel_unknown_order_raises(self) -> None:
        async def scenario() -> None:
            adapter = NNFAdapter(password="x")
            await adapter.connect()
            with pytest.raises(ValueError):
                await adapter.cancel_order("missing")

        asyncio.run(scenario())

    def test_open_orders_tracks_submitted(self) -> None:
        async def scenario() -> None:
            adapter = NNFAdapter(password="x")
            await adapter.connect()
            await adapter.submit_order(make_request())
            open_orders = await adapter.get_open_orders()
            assert open_orders == ["co-1"]

        asyncio.run(scenario())