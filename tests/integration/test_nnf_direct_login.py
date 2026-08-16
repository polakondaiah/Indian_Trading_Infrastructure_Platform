"""Integration tests for the Chapter 11 direct-interface login sequence.

Exercises the full login flow against the loopback exchange server over a
real TCP transport: GR_REQUEST (2400) -> GR_RESPONSE (2401),
SECURE_BOX_REGISTRATION (23008/23009), BOX_SIGN_ON (23000/23001), then the
user logon (2300/2301). Matches the order of transaction-code exchanges
specified in Chapter 11 of the NNF v9.49 specification.
"""


import pytest

from trading_platform.gateways.nnf.loopback import FakeExchangeServer, LoopbackTransport
from trading_platform.gateways.nnf.protocol.codec import decode, encode
from trading_platform.gateways.nnf.protocol.messages import (
    MESSAGE_HEADER,
    BoxSignOffMessage,
    BoxSignOnRequestMessage,
    GrRequestMessage,
    GrResponseMessage,
    SecureBoxRegistrationRequestMessage,
    SignOnMessage,
)


@pytest.fixture
async def direct_server():
    server = FakeExchangeServer()
    await server.start()
    yield server
    await server.close()


class TestDirectInterfaceLogin:
    async def test_full_login_sequence(self, direct_server) -> None:
        transport = LoopbackTransport(direct_server.bound_port)
        await transport.connect()
        try:
            # 1. Gateway router request -> response with session key + crypto.
            await transport.send(
                encode(
                    GrRequestMessage(
                        header=MESSAGE_HEADER(transaction_code=2400, message_length=48),
                        box_id=100,
                        broker_id="BR001",
                    )
                )
            )
            response = await transport.receive()
            header, message = decode(response)
            assert header.transaction_code == 2401
            assert isinstance(message, GrResponseMessage)
            assert message.box_id == 100
            assert message.session_key == "SESSKEY1"

            # 2. Secure box registration -> acknowledgment.
            await transport.send(
                encode(
                    SecureBoxRegistrationRequestMessage(
                        header=MESSAGE_HEADER(transaction_code=23008, message_length=42),
                        box_id=100,
                    )
                )
            )
            response = await transport.receive()
            header, message = decode(response)
            assert header.transaction_code == 23009
            assert header.error_code == 0

            # 3. Box sign-on with the session key -> box sign-on response.
            await transport.send(
                encode(
                    BoxSignOnRequestMessage(
                        header=MESSAGE_HEADER(transaction_code=23000, message_length=60),
                        box_id=100,
                        broker_id="BR001",
                        session_key="SESSKEY1",
                    )
                )
            )
            response = await transport.receive()
            header, message = decode(response)
            assert header.transaction_code == 23001
            assert message.box_id == 100

            # 4. User logon (Trim-NNF show-index) -> logon response.
            await transport.send(
                encode(
                    SignOnMessage(
                        header=MESSAGE_HEADER(transaction_code=2300, message_length=278),
                        user_id=7,
                        broker_id="BR001",
                    )
                )
            )
            response = await transport.receive()
            header, message = decode(response)
            assert header.transaction_code == 2301
            assert isinstance(message, SignOnMessage)
            assert message.user_id == 7
        finally:
            await transport.close()

    async def test_invalid_session_key_rejected(self, direct_server) -> None:
        transport = LoopbackTransport(direct_server.bound_port)
        await transport.connect()
        try:
            await transport.send(
                encode(
                    GrRequestMessage(
                        header=MESSAGE_HEADER(transaction_code=2400, message_length=48),
                        box_id=100,
                        broker_id="BR001",
                    )
                )
            )
            await transport.receive()
            await transport.send(
                encode(
                    SecureBoxRegistrationRequestMessage(
                        header=MESSAGE_HEADER(transaction_code=23008, message_length=42),
                        box_id=100,
                    )
                )
            )
            await transport.receive()
            await transport.send(
                encode(
                    BoxSignOnRequestMessage(
                        header=MESSAGE_HEADER(transaction_code=23000, message_length=60),
                        box_id=100,
                        broker_id="BR001",
                        session_key="WRONGKEY",
                    )
                )
            )
            response = await transport.receive()
            header, _message = decode(response)
            assert header.transaction_code == 23001
            assert header.error_code != 0
        finally:
            await transport.close()

    async def test_box_sign_off_echoed(self, direct_server) -> None:
        transport = LoopbackTransport(direct_server.bound_port)
        await transport.connect()
        try:
            await transport.send(
                encode(
                    BoxSignOffMessage(
                        header=MESSAGE_HEADER(transaction_code=20322, message_length=42),
                        box_id=100,
                    )
                )
            )
            response = await transport.receive()
            header, message = decode(response)
            assert header.transaction_code == 20322
            assert message.box_id == 100
        finally:
            await transport.close()
