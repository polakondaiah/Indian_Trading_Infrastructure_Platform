"""Integration tests: Chapter 5/6 spread orders and spread MBP over the loopback.

The loopback exchange accepts spread order entries (2100/2102/2104) returning
spread confirmations (2124/2125/2126), plus spread modify (2118 -> 2136) and
cancel (2106 -> 2130). The broadcast server streams a spread MBP delta (7211)
on its master-data tick, which the provider ingests.
"""


from trading_platform.domain.enums import Exchange, InstrumentType
from trading_platform.domain.models import Instrument
from trading_platform.gateways.nnf import (
    BroadcastInstrumentConfig,
    FakeBroadcastServer,
    FakeExchangeServer,
    LoopbackBroadcastTransport,
    LoopbackTransport,
)
from trading_platform.gateways.nnf.protocol.broadcast import (
    unpack_broadcast_envelope,
)
from trading_platform.gateways.nnf.protocol.codec import decode, decode_broadcast, encode
from trading_platform.gateways.nnf.protocol.messages import (
    MESSAGE_HEADER,
    SignOnMessage,
    SpdOrderEntryMessage,
)
from trading_platform.market_data.nnf import NNFBroadcastMarketDataProvider


def _header(code: int) -> MESSAGE_HEADER:
    return MESSAGE_HEADER(transaction_code=code, message_length=480)


def make_instruments() -> dict[int, Instrument]:
    return {
        123456: Instrument(
            instrument_id="inst-nifty",
            exchange=Exchange.NSE,
            symbol="NIFTY",
            instrument_type=InstrumentType.FUTURES,
        ),
    }


async def _sign_on(transport: LoopbackTransport) -> None:
    await transport.send(encode(SignOnMessage(header=_header(2300), user_id=7)))
    await transport.receive()


class TestSpreadLoopback:
    async def test_spread_order_entry_returns_confirmation(self) -> None:
        server = FakeExchangeServer()
        await server.start()
        transport = LoopbackTransport(server.bound_port)
        await transport.connect()
        try:
            await _sign_on(transport)
            await transport.send(
                encode(
                    SpdOrderEntryMessage(
                        header=_header(2100),
                        trader_id=7,
                        token_no=100,
                        buy_sell_indicator=1,
                        volume=75,
                        price=12000,
                    )
                )
            )
            response = await transport.receive()
            header, message = decode(response)
            assert header.transaction_code == 2124
            assert isinstance(message, SpdOrderEntryMessage)
            assert message.order_number == 1
            assert server.order_state(1) is not None
        finally:
            await transport.close()
            await server.close()

    async def test_twol_entry_returns_twol_confirmation(self) -> None:
        server = FakeExchangeServer()
        await server.start()
        transport = LoopbackTransport(server.bound_port)
        await transport.connect()
        try:
            await _sign_on(transport)
            await transport.send(
                encode(
                    SpdOrderEntryMessage(
                        header=_header(2102),
                        trader_id=7,
                        token_no=100,
                        volume=75,
                    )
                )
            )
            response = await transport.receive()
            header, message = decode(response)
            assert header.transaction_code == 2125
            assert isinstance(message, SpdOrderEntryMessage)
        finally:
            await transport.close()
            await server.close()

    async def test_spread_modify_and_cancel(self) -> None:
        server = FakeExchangeServer()
        await server.start()
        transport = LoopbackTransport(server.bound_port)
        await transport.connect()
        try:
            await _sign_on(transport)
            await transport.send(
                encode(SpdOrderEntryMessage(header=_header(2100), trader_id=7, volume=75))
            )
            await transport.receive()
            await transport.send(
                encode(
                    SpdOrderEntryMessage(
                        header=_header(2118), trader_id=7, order_number=1, volume=100
                    )
                )
            )
            header, message = decode(await transport.receive())
            assert header.transaction_code == 2136
            assert message.order_number == 1
            assert server.order_state(1).volume == 100

            await transport.send(
                encode(
                    SpdOrderEntryMessage(
                        header=_header(2106), trader_id=7, order_number=1
                    )
                )
            )
            header, message = decode(await transport.receive())
            assert header.transaction_code == 2130
            assert server.order_state(1).cancelled is True
        finally:
            await transport.close()
            await server.close()


class TestSpreadMbpBroadcast:
    async def test_spread_mbp_streams_into_provider(self) -> None:
        server = FakeBroadcastServer(
            instruments=[
                BroadcastInstrumentConfig(token=123456, reference_price=12000),
            ],
            interval_seconds=0.005,
            seed=7,
            master_data_interval_ticks=2,
        )
        await server.start()
        provider = NNFBroadcastMarketDataProvider(make_instruments())
        transport = LoopbackBroadcastTransport(port=server.bound_port)
        await transport.connect()
        try:
            for _ in range(12):
                envelope = await transport.receive_envelope()
                _, packets = unpack_broadcast_envelope(envelope)
                for packet in packets:
                    header, message = decode_broadcast(packet)
                    provider.ingest(message)
            spread = provider.get_spread_mbp(123456)
            assert spread is not None
            assert spread.token1 == 123456
            assert spread.mbp_buy >= 1
            assert spread.mbp_sells[0].price > 0

            master = provider.get_spread_master(123456, 223456)
            assert master is not None
            assert master.eligibility == 1
            assert master.reference_price == 12000
        finally:
            await transport.close()
            await server.close()