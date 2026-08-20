# NNF Protocol Completion Plan

Goal: bring the platform's NNF protocol implementation to complete coverage of the
`TP_FO_Trimmed_NNF_PROTOCOL_9.49` specification, verified with unit + integration tests,
keeping all existing behaviour green. This is the successor to the 10-phase master plan;
the NNF layer is already faithful for the core order/trade/broadcast path and this plan
closes every remaining chapter of the spec.

Ground truth: `/tmp/opencode/nnf_protocol.txt` (extracted from
`TP_FO_Trimmed_NNF_PROTOCOL_9.49_20260522184310.pdf`). Table-of-contents at line ~438;
`LIST OF TRANSACTION CODES` appendix at line ~13219.

## Current coverage (already implemented, keep unchanged)

| Area | Transcodes | Status |
|---|---|---|
| Message header / broadcast header / inner header | MESSAGE_HEADER, BCAST_HEADER | done |
| Logon / logoff | 2300/2301, 2320/2321, 23506 heartbeat | done |
| Error / invalid length | 2302, 2322 | done |
| Order entry / mod / cxl (full MS_OE_REQUEST layout) | 2000, 2040, 2070, 2012/2013 price, 2042/2072 rejects | done |
| Order responses | 2073, 2074, 2075, 2231 | done |
| Trade mod / cxl family | 5445, 2287, 2288, 5440, 5441, 2282, 2286, 2223 | done |
| Trades / trade confirm | 2222, 2212, 2286, 5440/5441 | done |
| Message download | 7000/7011/7021/7031 | done |
| Broadcast quotes | 7200 (MBO/MBP), 7208 (only-MBP), 7202 (ticker/index) | done |
| Trimmed-NNF family | 20000/20040/20060/20070/20073/20074/20075/20222 | done |

## Work items by spec chapter

### Chapter 3 — Logon and Download (partial)

- [x] `MS_SYSTEM_INFO_REQ` (1600, 44 bytes) / `MS_SYSTEM_INFO_DATA` (1601, 106 bytes)
  with `ST_MARKET_STATUS` (8B), `ST_EX_MARKET_STATUS` (8B), `ST_PL_MARKET_STATUS` (8B).
- [x] `EXCH_PORTFOLIO_REQ` (1775, 44 bytes) / `EXCH_PORTFOLIO_RESP` (1776, 329 bytes:
  NoOfRecords SHORT@40, MoreRecords CHAR@42, records).
- [x] Update Local Database download family:
  `MS_UPDATE_LOCAL_DATABASE` (7300, 82 bytes), `UPDATE_LOCALDB_HEADER` (7307, 42 bytes),
  `UPDATE_LOCALDB_DATA` (7304, 80–548 bytes, wrapped in INNER_MESSAGE_HEADER),
  `UPDATE_LOCALDB_TRAILER` (7308, 42 bytes).

### Chapter 4 — Order and Trade Management (partial)

- [x] Batch order cancellation (9002).
- [x] Kill switch request / response.
- [ ] Order limit update (interactive).

### Chapter 5 — Spread order and trade management (implemented)

- [x] `MS_SPD_OE_REQUEST` (480 bytes) covering spread order entry (2100), spread order
  modification (2106/2118), spread order cancel (2124), plus response transcodes
  (2102/2104, 2124-2127, 2130-2133, 2136, 2155/2156, 20408-20416).
- [x] `MS_SPD_MKT_INFO` (7211) spread market-by-price broadcast (204 bytes, five
  level buy/sell, total order volume, price differences).
- [x] Enhanced spread MBP `BCAST_ENHNCD_SPD_MBP_DELTA` (17211, 248 bytes).
- [x] Spread combination master update broadcast (7309/7341, `MS_SPD_UPDATE_INFO` 132 bytes).

### Chapter 6 — 2L/3L order and trade management (implemented)

- [x] 2L/3L order entry via `MS_SPD_OE_REQUEST` (2102, 2104) and responses.

### Chapter 7 — Unsolicited messages (implemented)

- [x] Freeze approve/reject responses (2073/2231 via ORDER ENTRY REQUEST layout, reason codes 17/18).
- [x] Order limit update (interactive/broadcast control messages) — 5731/5733/5772 (Ch 13 structures).
- [x] Change in trading status message (5295 interactive / 6501 broadcast).
- [x] Market-wide OI limit messages (6501 with ActionCode 'MWL'); member violation messages
  (5295 with ActionCode 'MAR').
- [x] Trade confirmation 2222, stop-loss/MIT trigger notification 2212, trade mod/cancel
  confirmations 2282/2286/2287/2288, trade inquiry family 5440/5441/5445/2223.

### Chapter 8 — Bhavcopy (implemented)

- [x] `MS_RP_HDR` / `MS_RP_MARKET_STATS` (1833) regular + `ENHNCD_MS_RP_MARKET_STATS` (11833) /
  `MS_RP_TRAILER` (1833, MessageType 'T'/'Z'/'N'), dispatch by MessageType.
- [x] `MKT_IDX_RPT_DATA` (1836), `IND_IDX_RPT_DATA` (1837), `SECT_IDX_RPT_DATA` (1838).
- [x] Spread bhavcopy `SPD_BC_JRNL_VCT_MSG` (1862): header/stats/trailer, `SPD_STATS_DATA`.
- [x] Loopback `push_bhavcopy()` streams the full end-of-day sequence to connected clients.

### Chapter 9 — Broadcast (implemented)

- [x] Compression / sequential packing handled by BcastPackData envelope (verified).
- [x] General message broadcast `MS_BCAST_CONT_MESSAGE` (5294).
- [x] System status/parameter change broadcast `BCAST_SYSTEM_INFORMATION_OUT` (7206, 106 bytes).
- [x] `MS_SECURITY_UPDATE_INFO` (7305) security master change, 298 bytes.
- [x] `MS_BCAST_INDEX_MSTR_CHG` (7325, 450 bytes) and `BCAST_INDEX_MAP_TABLE` (7326, 452 bytes).
- [x] `MS_INSTRUMENT_UPDATE_INFO` (7324) instrument master change.
- [x] `PARTICIPANT_UPDATE_INFO` (7306) participant status change, 84 bytes.
- [x] `MS_SECURITY_STATUS_UPDATE_INFO` (7320/7210) security status change, 462 bytes.
- [x] Turnover limit exceeded / broker reactivated (9010/9011).
- [x] Market status change broadcasts (6511/6521/6531/6541/6571).
- [x] Market watch update `BCAST_MW_ROUND_ROBIN` (7201, 498 bytes) /
  `BCAST_ENHNCD_MW_ROUND_ROBIN` (17201, 492 bytes).
- [x] Multiple index broadcast `BCAST_INDICES` (7207, 468 bytes).
- [x] Industry index broadcast `BCAST_INDUSTRY_INDEX_UPDATE` (7203, 442 bytes).
- [x] Global indices and contracts broadcast `GI_INDICES_ASSETS` (7732, 138 bytes) /
  `GI_CONTRACT_ASSETS` (7733, 162 bytes) — MESSAGE_HEADER framed.
- [x] Spread market-by-price (7211).
- [x] Spread combination master update broadcast (7309).
- [x] Underlying open interest `MKT_MVMT_CM_OI_IN` (7130, 504 bytes) /
  `ENHNCD_MKT_MVMT_CM_OI_IN` (17130, 508 bytes).
- [x] Limit price protection ranges `BCAST_LIMIT_PRICE_PROTECTION_RANGE` (7220, 344 bytes).
- [x] Reference price broadcast `BCAST_CAS_REF_PRICE` (7338, 422 bytes).
- [x] Security open message `SECURITY_OPEN_PRICE` (6013, 62 bytes).

### Chapter 10 — Encryption/decryption (implemented)

- [x] AES-256-GCM transform (`AesGcmTransform`): 32-byte session key, 16-byte IV
  (8 static + 8 dynamic message counter), 12-byte additional key (AAD), 16-byte
  tag; independent enc/dec dynamic-IV counters per the annexure pseudocode.
- [x] Pluggable `FrameTransform` on the direct-interface framing: the checksum
  slot carries the GCM tag and the message-data slot the ciphertext (plaintext
  length preserved); `parse_direct_frame`/`read_direct_frame` verify the tag.
- [x] Wired into `TcpTransport.transform` and `FakeExchangeServer.direct_transform`;
  encrypted sign-on + order flow verified end to end over a real TCP socket.

### Chapter 11 — Direct interface (missing login sequence)

- [x] Gateway Router Request (2400) / Response (2401).
- [x] Secure Box Registration Request (23008) / Response (23009).
- [x] Box Sign On Request (23000) / Response (23001).
- [x] User logon with ShowIndex='T' (already partial in loopback).
- [x] Box Sign Off (20322).
- [x] Live connection path: GR request/response (2400/2401) over a short TLS or plain
  socket, secure-box registration, AES-256-GCM arming after 23008, box sign-on
  (23000) and user logon; DR-style reconnect re-runs the whole GR + box sequence.
- [x] Sequence ordering + retransmission on reconnect.

### Chapter 12 — Exception handling (partial)

- [x] Verify `MS_BCAST_CONT_MESSAGE` (5294) doubles as DR-45 outage message.

### Chapter 13 — CM-BM functionalities (partial)

- [x] Branch order value limit update (5716/5717).
- [x] User order value limit update (5730/5731).
- [x] Normal order limit update (5732/5733).
- [x] Spread order limit update (5771/5772).
- [x] Reset userid (5584/5585).
- [x] Reset password (5740/5741).
- [x] Cancel-on-logout (COL) status (5744/5745).
- [x] Trade-modification status (5738/5739) (also covers trade-cancellation status via AlphaChar).
- [x] Unlock user (5427/5428, 5483/5484).
- [x] Member-level and user-level kill switch (request only; response modelled via 2062).

### Chapter 14/15 — Give-up / Immediate ack (implemented)

- [x] Give-up approve/reject confirmation (Ch 14): GIVEUP_RESPONSE 4506/4507
  (ReasonCode + 79-byte GIVEUP), giveup_flag 'A'/'R', loopback push_give_up.
- [x] Immediate order acknowledgement (Ch 15): MS_ACK_RESPONSE (22 bytes)
  responses 20401/20403/20405/20407/20409/20411/20413/20415/20417, and the
  ack request transcodes 20400/20402/20404/20406/20408-20416 handled by the
  loopback with a quick ack before the final confirmation.

## Execution phases (each: implement + unit test + loopback wiring + integration test + gates + commit)

- [x] **Phase A** — Ch 11 direct-interface login: 2400/2401, 23008/23009, 23000/23001, 20322
  (+ sequence, show-index 'T' user logon, reconnect support).  *committed*
- [x] **Phase B** — Ch 3: system info 1600/1601, portfolio 1775/1776, update-LDB 7300/7307/7304/7308.  *committed*
- [x] **Phase C** — Ch 4: batch cancel 9002, kill switch, order limit update.  *committed*
- [x] **Phase D** — Ch 9 broadcast master data: 7305, 7324, 7306, 7320/7210, 9010/9011,
  market status 6511/6521/6531/6571, 6501, 5294/5295 — wired into `market_data/nnf.py`.
  *committed*. Remaining: 7325/7326, 7206, 6013, market watch 7201/17201, indices
  7203/7204, spread MBP 7211, OI 7130, limit protection 7220, reference price 7338.
- [x] **Phase E** — Ch 13 CM-BM: 5716/5717, 5730/5731, 5732/5733, 5771/5772, 5740/5741,
  5744/5745, 5738/5739, 5427/5428/5483/5484.  *committed*. Remaining: reset userid
  5584/5585.
- [x] **Phase F** — Ch 5/6 spread + 2L/3L: MS_SPD_OE_REQUEST family + 7211 + spread master.
  *committed* (spread order family 2100/2102/2104/2106/2118 + confirmations, spread
  MBP 7211 + enhanced 17211, spread combination master 7309, loopback confirmations,
  broadcast streaming, provider spread cache).
- **Phase G** — Ch 7/8/10/14/15: freeze, OI/violation, bhavcopy (1833 family), encryption
  pluggable transform, give-up, immediate ack.
- [x] **Phase H** — Ch 9 broadcast completion + Ch 13 reset userid: market watch 7201/17201,
   security open 6013, indices 7207/7203, global indices/contracts 7732/7733, underlying OI
   7130/17130, limit protection 7220, reference price 7338, index master 7325/7326, system
   info 7206, reset userid 5584/5585. Wired into codec, fixtures, loopback streaming, and
    `market_data/nnf.py` provider.  *committed*. Remaining:
    order limit update (Ch 4), sequence ordering/reconnect (Ch 11), DR-45 outage verification
    (Ch 12), member/user kill switch response (Ch 13). (Completed in Phase J.)
- [x] **Phase I** — Live NNF direct-interface path (`nnf_live` backend): 136-byte
   new-encryption GR_RESPONSE layout + codec branch, `derive_aes_gcm_transform`, TLS
   option on `TcpTransport`, loopback new-encryption mode with per-connection transform
   arming, `LiveNnfAdapter`/`LiveNnfConfig` (GR handshake, box login, reconnect), app
   wiring (config, services, main) and `.env.example`.  *committed*.
   Remaining: sequence retransmission (Ch 11), DR-45 outage verification (Ch 12).
- [x] **Phase J** — Ch 11/12/13 completion + DR-45: per-connection transform tracking on the
   loopback so armed transforms do not leak across reconnects; reconnect journal pull
   (`retransmit(watermark)`) in both adapters so messages broadcast while the member was
   down are recovered; DR-45 outage flow (`push_outage` on the loopback, 5294 handled
   under a MESSAGE_HEADER on the interactive channel, adapter clears outstanding orders
   on start-of-outage and exposes `outage_active`, provider `is_outage_active()`); order
   limit update (Ch 4) and member/user kill switch response (Ch 13) verified as already
   implemented.  Remaining: none.  *(pending commit)*

## Gates (run after every phase)

```
.venv/bin/python -m pytest -q
.venv/bin/ruff check src tests
.venv/bin/mypy src
cd frontend && npm run build
```

Then update the README NNF-coverage table and commit with message
`NNF completion: <chapter>/<family> against v9.49 spec`.
