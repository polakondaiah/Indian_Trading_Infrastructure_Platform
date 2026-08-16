"""Unit tests for Chapter 13 CM-BM messages (limits, reset, unlock).

Covers branch order value limit (5716/5717), user order value limit
(5730/5731), normal/spread order limit (5732/5733/5771/5772), reset password
(5740/5741), COL status (5744/5745), trade-mod status (5738/5739) and user
unlock (5427/5428/5483/5484). Expectations derive from the NSE NNF v9.49
Chapter 13 tables (110-123).
"""

import struct

import pytest

from trading_platform.gateways.nnf.fixtures import (
    build_branch_order_value_limit_update,
    build_col_user_status_change,
    build_normal_order_limit_update,
    build_reset_user_password,
    build_spread_order_limit_update,
    build_user_addr_unlock_request,
    build_user_order_value_limit_update,
    build_user_trd_mod_status_change,
)
from trading_platform.gateways.nnf.protocol.codec import (
    NNFCodec,
    decode,
    encode,
    validate_cm_bm_layout,
)
from trading_platform.gateways.nnf.protocol.messages import (
    MESSAGE_HEADER,
    BranchOrderValueLimitUpdateMessage,
    ColUserStatusChangeRequest,
    ColUserStatusChangeResponse,
    NormalOrderLimitUpdateMessage,
    ResetUserPasswordMessage,
    UserAddrUnlockConfirmMessage,
    UserAddrUnlockRequest,
    UserOrderValueLimitUpdateMessage,
    UserTrdModCxlStatusChangeRequest,
    UserTrdModCxlStatusChangeResponse,
)

codec = NNFCodec()


def _header(code: int, length: int) -> MESSAGE_HEADER:
    return MESSAGE_HEADER(transaction_code=code, message_length=length)


class TestCmBmLayout:
    def test_validate_cm_bm_layout_passes(self) -> None:
        validate_cm_bm_layout()

    @pytest.mark.parametrize(
        "builder",
        [
            build_branch_order_value_limit_update,
            build_user_order_value_limit_update,
            build_normal_order_limit_update,
            build_spread_order_limit_update,
            build_reset_user_password,
            build_col_user_status_change,
            build_user_trd_mod_status_change,
            build_user_addr_unlock_request,
        ],
    )
    def test_fixture_round_trip(self, builder) -> None:
        message = builder()
        raw = encode(message)
        header, decoded = decode(raw)
        assert type(decoded) is type(message)
        assert header.transaction_code == message.header.transaction_code
        assert len(raw) == message.packet_length


class TestBranchOrderValueLimit:
    def test_round_trip(self) -> None:
        message = build_branch_order_value_limit_update()
        raw = encode(message)
        assert len(raw) == 136
        # BrokerId CHAR5@40, BranchId SHORT@70.
        assert raw[40:45] == b"BR001"
        assert raw[70:72] == bytes.fromhex("0007")
        header, decoded = decode(raw)
        assert header.transaction_code == 5716
        assert type(decoded) is BranchOrderValueLimitUpdateMessage
        assert decoded.branch_id == 7
        assert len(decoded.branch_limits) == 2
        assert decoded.branch_limits[0].branch_buy_value_limit == 1_000_000_000
        assert decoded.branch_limits[1].branch_sell_value_limit == 750_000_000

    def test_defaults_round_trip(self) -> None:
        message = BranchOrderValueLimitUpdateMessage(
            header=_header(5717, 136), broker_id="BR001", branch_id=1
        )
        raw = encode(message)
        header, decoded = decode(raw)
        assert header.transaction_code == 5717
        assert len(decoded.branch_limits) == 2
        assert decoded.branch_limits[0].branch_buy_value_limit == 0.0
        assert decoded.branch_limits[1].branch_sell_value_limit == 0.0


class TestUserOrderValueLimit:
    def test_round_trip(self) -> None:
        message = build_user_order_value_limit_update()
        raw = encode(message)
        assert len(raw) == 208
        # BranchId SHORT@46, UserId LONG@74.
        assert raw[46:48] == bytes.fromhex("0007")
        assert raw[74:78] == bytes.fromhex("00000005")
        header, decoded = decode(raw)
        assert type(decoded) is UserOrderValueLimitUpdateMessage
        assert decoded.user_id == 5
        assert len(decoded.user_limits) == 2
        assert decoded.user_limits[0].user_order_buy_value_limit == 1_000_000_000
        assert decoded.user_limits[1].user_order_sell_value_limit == 300_000_000


class TestNormalOrderLimit:
    def test_round_trip(self) -> None:
        message = build_normal_order_limit_update()
        raw = encode(message)
        assert len(raw) == 66
        # UserId LONG@46, OrderQtyLimit DOUBLE@50.
        assert raw[46:50] == bytes.fromhex("00000005")
        qty = struct.unpack_from(">d", raw, 50)[0]
        assert qty == 100000
        header, decoded = decode(raw)
        assert type(decoded) is NormalOrderLimitUpdateMessage
        assert decoded.user_id == 5
        assert decoded.order_qty_limit == 100000
        assert decoded.order_val_limit == 250_000_000_000

    def test_spread_variant_shares_layout(self) -> None:
        message = build_spread_order_limit_update()
        raw = encode(message)
        header, decoded = decode(raw)
        assert header.transaction_code == 5771
        assert type(decoded) is NormalOrderLimitUpdateMessage
        assert decoded.order_qty_limit == 50000


class TestResetUserPassword:
    def test_round_trip(self) -> None:
        message = build_reset_user_password()
        raw = encode(message)
        assert len(raw) == 58
        assert raw[40:44] == bytes.fromhex("00000005")
        header, decoded = decode(raw)
        assert header.transaction_code == 5740
        assert type(decoded) is ResetUserPasswordMessage
        assert decoded.user_id == 5

    def test_response_code(self) -> None:
        message = ResetUserPasswordMessage(header=_header(5741, 58), user_id=3)
        raw = encode(message)
        header, decoded = decode(raw)
        assert header.transaction_code == 5741
        assert decoded.user_id == 3


class TestColUserStatusChange:
    def test_request_round_trip(self) -> None:
        message = build_col_user_status_change()
        raw = encode(message)
        assert len(raw) == 52
        assert raw[44:45] == b"1"
        header, decoded = decode(raw)
        assert type(decoded) is ColUserStatusChangeRequest
        assert decoded.col_user_bit == "1"

    def test_response_round_trip(self) -> None:
        message = ColUserStatusChangeResponse(
            header=_header(5745, 46),
            user_id=5,
            col_user_bit="0",
        )
        raw = encode(message)
        assert len(raw) == 46
        header, decoded = decode(raw)
        assert type(decoded) is ColUserStatusChangeResponse
        assert decoded.col_user_bit == "0"


class TestTrdModStatusChange:
    def test_request_round_trip(self) -> None:
        message = build_user_trd_mod_status_change()
        raw = encode(message)
        assert len(raw) == 52
        assert raw[44:45] == b"Y"
        header, decoded = decode(raw)
        assert type(decoded) is UserTrdModCxlStatusChangeRequest
        assert decoded.trd_mod_cxl_bit == "Y"

    def test_response_round_trip(self) -> None:
        message = UserTrdModCxlStatusChangeResponse(
            header=_header(5739, 46),
            user_id=5,
            trd_mod_cxl_bit="N",
        )
        raw = encode(message)
        assert len(raw) == 46
        header, decoded = decode(raw)
        assert type(decoded) is UserTrdModCxlStatusChangeResponse
        assert decoded.trd_mod_cxl_bit == "N"


class TestUserAddrUnlock:
    def test_request_round_trip(self) -> None:
        message = build_user_addr_unlock_request()
        raw = encode(message)
        assert len(raw) == 114
        assert raw[40:44] == bytes.fromhex("00000005")
        header, decoded = decode(raw)
        assert type(decoded) is UserAddrUnlockRequest
        assert decoded.user_id == 5

    @pytest.mark.parametrize("code", [5428, 5483, 5484])
    def test_confirm_approve_reject_share_layout(self, code: int) -> None:
        message = UserAddrUnlockConfirmMessage(
            header=_header(code, 80),
            user_id=5,
        )
        raw = encode(message)
        assert len(raw) == 80
        header, decoded = decode(raw)
        assert header.transaction_code == code
        assert type(decoded) is UserAddrUnlockConfirmMessage
        assert decoded.user_id == 5
