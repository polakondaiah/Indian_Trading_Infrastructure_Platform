"""Unit and integration tests for Chapter 4 batch cancellation and kill switch.

BATCH_ORDER_CANCEL (9002) and KILL_SWITCH_IN (2062) both reuse the full
MS_OE_REQUEST layout (316 bytes). Expectations derive from the NSE NNF v9.49
Chapter 4 (and Chapter 13) tables.
"""


from trading_platform.gateways.nnf.fixtures import (
    FIXTURE_PROVENANCE,
    NNF_FIXTURES,
)
from trading_platform.gateways.nnf.loopback import FakeExchangeServer, LoopbackTransport
from trading_platform.gateways.nnf.protocol.codec import decode, encode
from trading_platform.gateways.nnf.protocol.messages import (
    MESSAGE_HEADER,
    BatchOrderCancelMessage,
    KillSwitchMessage,
    OrderCancellationConfirmationMessage,
    OrderEntryMessage,
    OrderErrorMessage,
    SignOnMessage,
)

BATCH_ORDER_CANCEL = 9002
KILL_SWITCH_IN = 2062


def _header(code: int) -> MESSAGE_HEADER:
    return MESSAGE_HEADER(transaction_code=code, message_length=316)


class TestBatchOrderCancelCodec:
    def test_batch_cancel_is_316_bytes(self) -> None:
        assert len(NNF_FIXTURES["batch_order_cancel"]) == 316

    def test_batch_cancel_round_trip(self) -> None:
        message = BatchOrderCancelMessage(
            header=_header(BATCH_ORDER_CANCEL),
            trader_id=7,
            token_no=-1,
        )
        raw = encode(message)
        header, decoded = decode(raw)
        assert header.transaction_code == BATCH_ORDER_CANCEL
        assert type(decoded) is BatchOrderCancelMessage
        assert decoded.token_no == -1

    def test_kill_switch_is_316_bytes(self) -> None:
        assert len(NNF_FIXTURES["kill_switch"]) == 316

    def test_kill_switch_round_trip(self) -> None:
        message = KillSwitchMessage(
            header=_header(KILL_SWITCH_IN),
            trader_id=0,
            token_no=-1,
        )
        raw = encode(message)
        header, decoded = decode(raw)
        assert header.transaction_code == KILL_SWITCH_IN
        assert type(decoded) is KillSwitchMessage
        assert decoded.trader_id == 0


class TestBatchCancelIntegration:
    async def test_batch_cancel_over_loopback(self) -> None:
        server = FakeExchangeServer()
        await server.start()
        transport = LoopbackTransport(server.bound_port)
        await transport.connect()
        try:
            await transport.send(
                encode(
                    SignOnMessage(
                        header=_header(2300),
                        user_id=7,
                        broker_id="BR001",
                    )
                )
            )
            await transport.receive()
            await transport.send(
                encode(
                    OrderEntryMessage(
                        header=_header(2000),
                        trader_id=7,
                        token_no=100,
                        price=12000,
                        volume=75,
                    )
                )
            )
            confirmation = await transport.receive()
            conf_header, message = decode(confirmation)
            order_number = int(message.order_number)
            assert order_number == 1

            await transport.send(
                encode(
                    BatchOrderCancelMessage(
                        header=_header(BATCH_ORDER_CANCEL),
                        trader_id=7,
                        token_no=-1,
                    )
                )
            )
            response = await transport.receive()
            header, message = decode(response)
            assert header.transaction_code == 2075
            assert isinstance(message, OrderCancellationConfirmationMessage)
            assert server.order_state(order_number).cancelled is True
        finally:
            await transport.close()
            await server.close()


class TestKillSwitchIntegration:
    async def test_kill_switch_cancels_all_orders(self) -> None:
        server = FakeExchangeServer()
        await server.start()
        transport = LoopbackTransport(server.bound_port)
        await transport.connect()
        try:
            await transport.send(
                encode(SignOnMessage(header=_header(2300), user_id=7, broker_id="BR001"))
            )
            await transport.receive()
            for token in (100, 200):
                await transport.send(
                    encode(
                        OrderEntryMessage(
                            header=_header(2000),
                            trader_id=7,
                            token_no=token,
                            price=12000,
                            volume=75,
                        )
                    )
                )
                await transport.receive()

            await transport.send(
                encode(
                    KillSwitchMessage(
                        header=_header(KILL_SWITCH_IN),
                        trader_id=0,
                        token_no=-1,
                    )
                )
            )
            response = await transport.receive()
            header, message = decode(response)
            assert header.transaction_code == 2231
            assert isinstance(message, OrderErrorMessage)
            assert server.order_state(1).cancelled is True
            assert server.order_state(2).cancelled is True
        finally:
            await transport.close()
            await server.close()


class TestChapter4Fixtures:
    def test_fixture_provenance(self) -> None:
        assert FIXTURE_PROVENANCE == "SPEC_DERIVED_SYNTHETIC"

    def test_fixture_keys_present(self) -> None:
        assert "batch_order_cancel" in NNF_FIXTURES
        assert "kill_switch" in NNF_FIXTURES
