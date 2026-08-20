"""Live NNF direct-interface adapter (spec Chapter 11).

Composes the Chapter 11 box login sequence over a real TCP transport:

1. Gateway Router (GR): TLS connection to the GR host/port, GR_REQUEST (2400)
   -> GR_RESPONSE (2401) returning the allocated gateway host/port, session
   key and (in new-encryption mode) the AES-256-GCM material.
2. Secure box registration: unencrypted SECURE_BOX_REGISTRATION (23008/23009)
   on the gateway connection; this is the only unencrypted message.
3. Box sign-on: BOX_SIGN_ON (23000/23001) authenticated with the session key.
   When new encryption is enabled the AES-GCM transform is armed after the
   secure-box registration, so the box sign-on and every later frame are
   encrypted and authenticated.

The resulting connection is handed to :class:`NNFAdapter`, which performs the
user logon (2300/2301) and the full order/trade/retransmission flow. Swapping
the loopback transport for a real socket is the only change between the
simulated and live gateways.
"""

from __future__ import annotations

import asyncio
import contextlib
import ssl
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from trading_platform.domain.models import Execution
from trading_platform.gateways.nnf.adapter import NNFAdapter
from trading_platform.gateways.nnf.protocol.codec import NNFCodec, decode, encode
from trading_platform.gateways.nnf.protocol.encryption import (
    derive_aes_gcm_transform,
)
from trading_platform.gateways.nnf.protocol.messages import (
    MESSAGE_HEADER,
    BoxSignOnRequestMessage,
    GrRequestMessage,
    GrResponseMessage,
    SecureBoxRegistrationRequestMessage,
)
from trading_platform.gateways.nnf.transport import TcpTransport

codec = NNFCodec()


class LiveConnectionError(RuntimeError):
    """Raised when a live box login sequence step fails."""


@dataclass
class LiveNnfConfig:
    """Connection parameters for the live NNF direct interface."""

    gr_host: str = "127.0.0.1"
    gr_port: int = 0
    box_id: int = 0
    broker_id: str = ""
    user_id: int = 0
    password: str = ""
    #: Enable the new AES-256-GCM encryption methodology (spec Ch 10/11).
    new_encryption: bool = True
    #: TLS context for the GR connection (spec uses TLS 1.3 + CA certificate).
    gr_ssl: ssl.SSLContext | None = field(default=None, repr=False)
    #: Optional override of the gateway host/port returned by GR.
    gateway_host: str | None = None
    gateway_port: int | None = None


class LiveNnfAdapter(NNFAdapter):
    """NNFAdapter that completes the box login sequence before user logon.

    Runs GR -> secure-box registration -> box sign-on on a fresh
    :class:`TcpTransport`, then delegates to :class:`NNFAdapter` for the user
    logon and order flow. ``transport_factory`` (built internally) re-runs the
    whole box login sequence, so :meth:`reconnect` recovers end to end.
    """

    def __init__(
        self,
        *,
        config: LiveNnfConfig,
        on_execution: Callable[[Execution], Awaitable[object]] | None = None,
        heartbeat_interval_seconds: float | None = None,
    ) -> None:
        self._live_config = config
        super().__init__(
            user_id=config.user_id,
            password=config.password,
            broker_id=config.broker_id,
            transport=TcpTransport(config.gateway_host or config.gr_host, 0),
            on_execution=on_execution,
            heartbeat_interval_seconds=heartbeat_interval_seconds,
        )
        self._live_session: TcpTransport | None = None

    async def connect(self) -> None:
        """Establish the full live NNF session.

        Runs the box login sequence (GR, secure-box registration, box sign-on)
        to obtain an authenticated and possibly encrypted gateway connection,
        then performs the user logon (2300/2301) via :meth:`NNFAdapter.connect`.
        """
        transport = await self._box_login_transport()
        self._transport = transport
        self._live_session = transport
        await super().connect()

    async def reconnect(self) -> None:
        """Re-establish the session end to end (new GR + box login).

        Also pulls the journal from the sequence watermark so messages sent
        while the member was disconnected are recovered (DR-45 / Ch 11).
        """
        watermark = max(0, self._expected_sequence - 1)
        await self._stop_heartbeat()
        self._session_active = False
        if self._pump_task is not None:
            self._pump_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._pump_task
            self._pump_task = None
        while not self._pending.empty():
            self._pending.get_nowait()
        live = self._live_session
        if live is not None:
            with contextlib.suppress(Exception):
                await live.close()
        self._live_session = None
        self._transport = TcpTransport(
            self._live_config.gateway_host or self._live_config.gr_host, 0
        )
        await self.connect()
        with contextlib.suppress(Exception):
            # The DR replay is best-effort; the next live frame still triggers
            # gap recovery if this pull fails.
            await self.retransmit(watermark)

    async def _box_login_transport(self) -> TcpTransport:
        """Run GR + secure-box registration + box sign-on, return the transport.

        The GR exchange is queried on a short-lived TLS connection; the
        allocated gateway host/port and session key are then used to open the
        gateway connection. With new encryption the AES-GCM transform is armed
        immediately after the unencrypted secure-box registration, so the box
        sign-on and all later frames are encrypted/authenticated.
        """
        gr = await self._gr_handshake()
        gateway_host = self._live_config.gateway_host or gr.ip_address.strip()
        gateway_port = self._live_config.gateway_port or gr.port
        if not gateway_host or not gateway_port:
            raise LiveConnectionError("GR response did not provide a gateway address")
        transport = TcpTransport(gateway_host, gateway_port)
        await transport.connect()

        # Secure box registration: the only unencrypted message on the gateway
        # connection (spec Ch 11). Arm the AES-GCM transform immediately after
        # sending it, because the exchange encrypts the registration response
        # and every later frame.
        await transport.send(
            encode(
                SecureBoxRegistrationRequestMessage(
                    header=MESSAGE_HEADER(
                        transaction_code=23008, message_length=42
                    ),
                    box_id=self._live_config.box_id,
                )
            )
        )
        if self._live_config.new_encryption:
            transport.transform = derive_aes_gcm_transform(gr)
        header, message = decode(await transport.receive())
        if header.transaction_code != 23009:
            raise LiveConnectionError(
                f"secure box registration failed (received {header.transaction_code})"
            )

        # Box sign-on authenticated with the session key (encrypted in new mode).
        await transport.send(
            encode(
                BoxSignOnRequestMessage(
                    header=MESSAGE_HEADER(
                        transaction_code=23000, message_length=60
                    ),
                    box_id=self._live_config.box_id,
                    broker_id=self._live_config.broker_id,
                    session_key=gr.session_key,
                )
            )
        )
        header, message = decode(await transport.receive())
        if header.transaction_code != 23001 or header.error_code != 0:
            raise LiveConnectionError(
                f"box sign-on failed (error {header.error_code})"
            )
        return transport

    async def _gr_handshake(self) -> GrResponseMessage:
        """Query the gateway router and return the parsed GR_RESPONSE message."""
        config = self._live_config
        transport = TcpTransport(config.gr_host, config.gr_port, ssl=config.gr_ssl)
        await transport.connect()
        try:
            await transport.send(
                encode(
                    GrRequestMessage(
                        header=MESSAGE_HEADER(
                            transaction_code=2400, message_length=48
                        ),
                        box_id=config.box_id,
                        broker_id=config.broker_id,
                    )
                )
            )
            raw = await transport.receive()
        finally:
            with contextlib.suppress(Exception):
                await transport.close()
        header, message = decode(raw)
        if header.transaction_code != 2401 or not isinstance(
            message, GrResponseMessage
        ):
            raise LiveConnectionError(
                f"GR request failed (received {header.transaction_code})"
            )
        return message
