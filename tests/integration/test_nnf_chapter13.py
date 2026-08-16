"""Unit and integration tests for Chapter 13 CM-BM limit/reset/unlock messages.

Branch order value limit (5716/5717), user order value limit (5730/5731),
normal/spread order limit (5732/5733/5771/5772), reset password (5740/5741),
COL status (5744/5745), trade-mod status (5738/5739) and user unlock
(5427/5428) round-trip over the loopback exchange, echoing the request payload
with the response transaction code.
"""


from trading_platform.gateways.nnf.fixtures import (
    FIXTURE_PROVENANCE,
    NNF_FIXTURES,
)
from trading_platform.gateways.nnf.loopback import FakeExchangeServer, LoopbackTransport
from trading_platform.gateways.nnf.protocol.codec import decode, encode
from trading_platform.gateways.nnf.protocol.messages import (
    MESSAGE_HEADER,
    BranchOrderValueLimitUpdateMessage,
    ColUserStatusChangeRequest,
    ColUserStatusChangeResponse,
    NormalOrderLimitUpdateMessage,
    ResetUserPasswordMessage,
    SignOnMessage,
    UserAddrUnlockConfirmMessage,
    UserAddrUnlockRequest,
    UserOrderValueLimitUpdateMessage,
    UserTrdModCxlStatusChangeRequest,
    UserTrdModCxlStatusChangeResponse,
)


def _header(code: int, length: int) -> MESSAGE_HEADER:
    return MESSAGE_HEADER(transaction_code=code, message_length=length)


class TestChapter13Codec:
    def test_fixture_lengths(self) -> None:
        assert len(NNF_FIXTURES["branch_order_value_limit_update"]) == 136
        assert len(NNF_FIXTURES["user_order_value_limit_update"]) == 208
        assert len(NNF_FIXTURES["normal_order_limit_update"]) == 66
        assert len(NNF_FIXTURES["spread_order_limit_update"]) == 66
        assert len(NNF_FIXTURES["reset_user_password"]) == 58
        assert len(NNF_FIXTURES["col_user_status_change"]) == 52
        assert len(NNF_FIXTURES["user_trd_mod_status_change"]) == 52
        assert len(NNF_FIXTURES["user_addr_unlock_request"]) == 114

    def test_round_trips(self) -> None:
        cases = [
            BranchOrderValueLimitUpdateMessage(
                header=_header(5716, 136), broker_id="BR001", branch_id=1
            ),
            UserOrderValueLimitUpdateMessage(
                header=_header(5730, 208), broker_id="BR001", branch_id=1, user_id=5
            ),
            NormalOrderLimitUpdateMessage(
                header=_header(5732, 66), broker_id="BR001", user_id=5
            ),
            ResetUserPasswordMessage(header=_header(5740, 58), user_id=5),
            ColUserStatusChangeRequest(header=_header(5744, 52), user_id=5),
            UserTrdModCxlStatusChangeRequest(header=_header(5738, 52), user_id=5),
            UserAddrUnlockRequest(header=_header(5427, 114), user_id=5),
        ]
        for message in cases:
            header, decoded = decode(encode(message))
            assert type(decoded) is type(message)
            assert header.transaction_code == message.header.transaction_code


async def _sign_on(transport: LoopbackTransport) -> None:
    await transport.send(encode(SignOnMessage(header=_header(2300, 278), user_id=7)))
    await transport.receive()


class TestChapter13Loopback:
    async def test_branch_limit_update_echoes_response(self) -> None:
        server = FakeExchangeServer()
        await server.start()
        transport = LoopbackTransport(server.bound_port)
        await transport.connect()
        try:
            await _sign_on(transport)
            await transport.send(
                encode(
                    BranchOrderValueLimitUpdateMessage(
                        header=_header(5716, 136), broker_id="BR001", branch_id=3
                    )
                )
            )
            response = await transport.receive()
            header, message = decode(response)
            assert header.transaction_code == 5717
            assert isinstance(message, BranchOrderValueLimitUpdateMessage)
            assert message.branch_id == 3
        finally:
            await transport.close()
            await server.close()

    async def test_user_limit_update_echoes_response(self) -> None:
        server = FakeExchangeServer()
        await server.start()
        transport = LoopbackTransport(server.bound_port)
        await transport.connect()
        try:
            await _sign_on(transport)
            await transport.send(
                encode(
                    UserOrderValueLimitUpdateMessage(
                        header=_header(5730, 208), broker_id="BR001", user_id=5
                    )
                )
            )
            response = await transport.receive()
            header, message = decode(response)
            assert header.transaction_code == 5731
            assert isinstance(message, UserOrderValueLimitUpdateMessage)
            assert message.user_id == 5
        finally:
            await transport.close()
            await server.close()

    async def test_normal_limit_update_echoes_response(self) -> None:
        server = FakeExchangeServer()
        await server.start()
        transport = LoopbackTransport(server.bound_port)
        await transport.connect()
        try:
            await _sign_on(transport)
            await transport.send(
                encode(
                    NormalOrderLimitUpdateMessage(
                        header=_header(5732, 66),
                        broker_id="BR001",
                        user_id=5,
                        order_qty_limit=999,
                    )
                )
            )
            response = await transport.receive()
            header, message = decode(response)
            assert header.transaction_code == 5733
            assert isinstance(message, NormalOrderLimitUpdateMessage)
            assert message.order_qty_limit == 999
        finally:
            await transport.close()
            await server.close()

    async def test_spread_limit_update_echoes_response(self) -> None:
        server = FakeExchangeServer()
        await server.start()
        transport = LoopbackTransport(server.bound_port)
        await transport.connect()
        try:
            await _sign_on(transport)
            await transport.send(
                encode(
                    NormalOrderLimitUpdateMessage(
                        header=_header(5771, 66), broker_id="BR001", user_id=5
                    )
                )
            )
            response = await transport.receive()
            header, message = decode(response)
            assert header.transaction_code == 5772
            assert isinstance(message, NormalOrderLimitUpdateMessage)
        finally:
            await transport.close()
            await server.close()

    async def test_reset_password_echoes_response(self) -> None:
        server = FakeExchangeServer()
        await server.start()
        transport = LoopbackTransport(server.bound_port)
        await transport.connect()
        try:
            await _sign_on(transport)
            await transport.send(
                encode(ResetUserPasswordMessage(header=_header(5740, 58), user_id=5))
            )
            response = await transport.receive()
            header, message = decode(response)
            assert header.transaction_code == 5741
            assert isinstance(message, ResetUserPasswordMessage)
            assert message.user_id == 5
        finally:
            await transport.close()
            await server.close()

    async def test_col_status_change_echoes_response(self) -> None:
        server = FakeExchangeServer()
        await server.start()
        transport = LoopbackTransport(server.bound_port)
        await transport.connect()
        try:
            await _sign_on(transport)
            await transport.send(
                encode(
                    ColUserStatusChangeRequest(
                        header=_header(5744, 52), user_id=5, col_user_bit="1"
                    )
                )
            )
            response = await transport.receive()
            header, message = decode(response)
            assert header.transaction_code == 5745
            assert isinstance(message, ColUserStatusChangeResponse)
            assert message.col_user_bit == "1"
        finally:
            await transport.close()
            await server.close()

    async def test_trd_mod_status_change_echoes_response(self) -> None:
        server = FakeExchangeServer()
        await server.start()
        transport = LoopbackTransport(server.bound_port)
        await transport.connect()
        try:
            await _sign_on(transport)
            await transport.send(
                encode(
                    UserTrdModCxlStatusChangeRequest(
                        header=_header(5738, 52), user_id=5, trd_mod_cxl_bit="Y"
                    )
                )
            )
            response = await transport.receive()
            header, message = decode(response)
            assert header.transaction_code == 5739
            assert isinstance(message, UserTrdModCxlStatusChangeResponse)
            assert message.trd_mod_cxl_bit == "Y"
        finally:
            await transport.close()
            await server.close()

    async def test_user_unlock_echoes_confirm(self) -> None:
        server = FakeExchangeServer()
        await server.start()
        transport = LoopbackTransport(server.bound_port)
        await transport.connect()
        try:
            await _sign_on(transport)
            await transport.send(
                encode(UserAddrUnlockRequest(header=_header(5427, 114), user_id=5))
            )
            response = await transport.receive()
            header, message = decode(response)
            assert header.transaction_code == 5428
            assert isinstance(message, UserAddrUnlockConfirmMessage)
            assert message.user_id == 5
        finally:
            await transport.close()
            await server.close()


class TestChapter13Fixtures:
    def test_fixture_provenance(self) -> None:
        assert FIXTURE_PROVENANCE == "SPEC_DERIVED_SYNTHETIC"

    def test_fixture_keys_present(self) -> None:
        for key in (
            "branch_order_value_limit_update",
            "user_order_value_limit_update",
            "normal_order_limit_update",
            "spread_order_limit_update",
            "reset_user_password",
            "col_user_status_change",
            "user_trd_mod_status_change",
            "user_addr_unlock_request",
        ):
            assert key in NNF_FIXTURES
