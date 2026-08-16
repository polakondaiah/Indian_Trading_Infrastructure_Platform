"""Integration tests for Chapter 3 logon/download flows over the loopback.

Exercises system information (1600/1601), exchange portfolio (1775/1776) and
the update-local-database request (7300/7307) against the fake exchange
server over a real TCP loopback transport, matching the order of exchange
specified in Chapter 3 of the NNF v9.49 specification.
"""

import pytest

from trading_platform.gateways.nnf.loopback import FakeExchangeServer, LoopbackTransport
from trading_platform.gateways.nnf.protocol.codec import decode, encode
from trading_platform.gateways.nnf.protocol.messages import (
    MESSAGE_HEADER,
    ExchangePortfolioRequestMessage,
    SignOnMessage,
    SystemInfoDataMessage,
    SystemInfoRequestMessage,
    UpdateLdbHeaderMessage,
    UpdateLocalDatabaseMessage,
)


@pytest.fixture
async def server():
    exchange = FakeExchangeServer()
    await exchange.start()
    yield exchange
    await exchange.close()


async def _signed_on_transport(server):
    transport = LoopbackTransport(server.bound_port)
    await transport.connect()
    await transport.send(
        encode(
            SignOnMessage(
                header=MESSAGE_HEADER(transaction_code=2300, message_length=278),
                user_id=7,
                broker_id="BR001",
            )
        )
    )
    await transport.receive()
    return transport


class TestSystemInformation:
    async def test_system_info_flow(self, server) -> None:
        transport = await _signed_on_transport(server)
        try:
            await transport.send(
                encode(
                    SystemInfoRequestMessage(
                        header=MESSAGE_HEADER(transaction_code=1600, message_length=44),
                        last_update_portfolio_time=0,
                    )
                )
            )
            response = await transport.receive()
            header, message = decode(response)
            assert header.transaction_code == 1601
            assert isinstance(message, SystemInfoDataMessage)
            assert message.market_status.normal == 1
            assert message.board_lot_quantity == 75
            assert message.tick_size == 5
        finally:
            await transport.close()


class TestExchangePortfolio:
    async def test_portfolio_flow(self, server) -> None:
        transport = await _signed_on_transport(server)
        try:
            await transport.send(
                encode(
                    ExchangePortfolioRequestMessage(
                        header=MESSAGE_HEADER(transaction_code=1775, message_length=44),
                        last_update_dt_time=0,
                    )
                )
            )
            response = await transport.receive()
            header, message = decode(response)
            assert header.transaction_code == 1776
            assert message.number_of_records == 1
            assert message.records[0].portfolio == "DEFAULT"
            assert message.records[0].token == 1
            assert message.more_records == "N"
        finally:
            await transport.close()


class TestUpdateLocalDatabase:
    async def test_update_ldb_flow(self, server) -> None:
        transport = await _signed_on_transport(server)
        try:
            await transport.send(
                encode(
                    UpdateLocalDatabaseMessage(
                        header=MESSAGE_HEADER(transaction_code=7300, message_length=82),
                        last_update_security_time=0,
                        last_update_participant_time=0,
                        last_update_instrument_time=0,
                        last_update_index_time=0,
                        request_for_open_orders="N",
                    )
                )
            )
            response = await transport.receive()
            header, message = decode(response)
            assert header.transaction_code == 7307
            assert isinstance(message, UpdateLdbHeaderMessage)
        finally:
            await transport.close()
