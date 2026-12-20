# Mobile TiinyOS-style page (design spec, v0 draft)

Status: draft for Teague to read. No code exists. Written by Claude, 2026-12-20.

## Glossary

One term per concept, for the whole document.

| Term | Meaning |
|---|---|
| **device** | A physical Tiiny unit: the retail unit or the beta unit. |
| **route** | A woollama inferencer entry (for example `tiiny-fast`). It is config, not hardware. |
| **model** | A model row on a device. |
| **page** | The mobile web page this spec describes. |
| **license** | A Slurm license, one per device (`tiiny-<device>`), count 1 each. |

## 1. Goal, user and top tasks

One user: Teague, on his phone, on the LAN or the tailnet. The page is a
pocket version of what the TiinyOS desktop app shows. The desktop app has a
sidebar (Chat, Vault, Agent Store, Model Store, Dashboard), a dashboard with
NPU, SoC and RAM gauges, weekly token usage by model and by agent, and a tray
panel "Model Management". The tray panel lists models with type and RAM
percentage, a mark on the loaded one, and an "unload all" link. The page copies
these functions only. It does not copy the art or the branding.

Top five tasks, in order:

1. **Is it up?** Per device: reachable, and the NPU budget used.
2. **What is loaded?** Per device: loaded models, models now loading, NPU use.
3. **Would model X fit?** Show what a load would evict, before any load.
4. **Load or unload a model** (phase 2).
5. **Usage and disk:** tokens this week, free disk, models with an update available.

Tasks 1, 2 and 5 exist today in woollama #68 (read-only). Task 3 is read-only
and cheap. Task 4 is the first task that writes.

## 2. Read-only versus control

Reads are safe. Every control action below changes shared state on a
single-session device that "wedges under concurrent load" (one unit, measured by
Teague; I did not re-measure it).

| Action | Device route | Risk | Gate |
|---|---|---|---|
| Fit check | `GET /api/v1/models/{id}/unload_candidate` | None. A read. | None. |
| Load | `POST /api/v1/models/{id}/start` | Evicts another model. A cold load takes about 33 s and holds the device. Another client loses its model. | License check, then confirm. Show the fit check first. |
| Unload one | `POST /api/v1/models/{id}/stop` | An in-flight request fails. | License check, then confirm. |
| Unload all | `POST /api/v1/models/unload_all` | Same, for every model. | License check, then type-to-confirm. |
| Interrupt | `POST /api/v1/models/{id}/interrupt` | Cancels one generation; keeps the model. | Confirm. |
| Update model | `POST /api/v1/models/{id}/update` | Long download. Disk use. Unknown failure mode. | **Not in v1 or v2.** |
| Download, import, delete | various | Large, hard to reverse. | **Never in the page.** Use `ttt` or the desktop app. |

**License rule.** The license is an honour system: Slurm does not stop a
non-Slurm client from calling the device. The page therefore does the check
itself. Before any control action it reads the license state. If a job holds
that device's license, the page refuses and names the holder. There is one
override: a plain "I know" button, logged. The page never takes a license
itself in v2. A load is short; a held license would block batch jobs for no
gain. If Teague wants the page to hold one, that is open question Q4.

Assumption: woollamad can read license state (`scontrol show lic`, or the
Slurm REST API) from the router host. I did not verify that it has Slurm client tools.
That is open question Q3.

## 3. Where it runs and how it authenticates

Options measured against three needs: keep device keys server-side, reuse the
router's single-request gate, add little.

| Option | Keys | Gate | New parts |
|---|---|---|---|
| A. Extend woollamad (`/tiiny/*`) | Already server-side (`api_key_env`) | Same process as the queue | Write endpoints, auth |
| B. New TTt service | Needs its own copy of the keys | Bypasses the queue, so it can wedge the device | A new daemon and unit |
| C. Static page + API | Same as A | Same as A | Two deploy parts |

**Recommendation: A.** woollamad owns the keys, the queue and the page. #68
already serves a one-file page from the binary. v2 adds POST endpoints beside
the GET ones.

Authentication:

- Device keys stay in `woollamad.env` and in the server. No endpoint returns a
  key or a header. This rule is already in #68 and stays.
- Reads keep the present rule: Caddy adds the router token for four GET paths.
- **Writes get a second, separate secret.** Caddy must not add it. The page
  asks Teague for it once and keeps it in the phone's storage. A leaked read
  token then cannot load or unload.
- Writes go only through the router's queue (`parallel = 1`). A control action
  waits behind the request now in flight. It does not interrupt it.
- Reach: LAN and tailnet only. I found no tailnet setup in the files I read, so
  the tailnet route is an assumption (Q5).

## 4. Data model: device versus route

A route is not a device. Two routes (`tiiny-fast`, `tiiny-chat`) can point at
one device. The page must not show them as two devices. #68 lists devices by
inferencer, so two routes to one device would show twice.

```
device  {id, serial, address, kind: "real", ok, npu_used, disk_free,
         loaded[], installed[], license: {name, holder|null}}
route   {name, device_id, models[], default_model, parallel, queue_depth}
model   {id, name, type, npu_pct, installed, loaded, loading,
         update_available|null}
```

Rules:

- **Group by device.** Key a device by its management URL (or serial when the
  device reports it). Show each route under its device as a "route" row.
- **The device is the truth for residency.** The route's `models` list says what
  the router will serve, not what is loaded. The page shows both and marks the
  gap: "loaded, but no route serves it".
- **Absence is not zero.** `update_available` stays `null` when the device gives
  no bool. This follows #68.
- The device has no alias field. Aliases (`fast`, `smart`) live in
  the ttt alias file on the host. The page shows route names instead.
- Virtual entries (`virtual.default`) are route settings. The page labels them
  "route default", never as a model.
- Non-Tiiny routes (`ollama/` on the 2080Ti) are out of scope. They are not
  Tiiny devices.

## 5. Reuse and new work

| Reuse | From |
|---|---|
| Page, `/tiiny/api/devices`, `/models`, key handling, timeouts | woollama #68 |
| Device routes: `running`, `online_models`, `unload_candidate`, `storage`, `statistics/week_usage` | `docs/device-api.md` sections 2 and 4d |
| The meaning of each state ("loaded" means `status: running`; `running` holds two shapes) | `docs/device-api.md` section 5c |
| The hop order for a health view: name, port 80, `/data`, management API, NPU | `ttt doctor` |
| The "locked `/data`" hint: a 502 means `ttt unlock` | `ttt` |
| Fit logic | `ttt fits` |

New:

- Group-by-device in the API.
- A fit endpoint, a usage endpoint, a disk field.
- License read, and the refusal rule.
- POST endpoints, the second secret, and a log of every write.
- The mobile layout: one column, device cards, a bottom sheet for a load, no hover.

Nothing needs to be ported from the TTt Python code in v1. TTt supplies the
device facts and the `ttt` fallback. The code lives in woollama.

## 6. Phases

1. **v1, read-only (largely done in #68).** Add: group by device, show routes
   under it, fit check, disk and weekly tokens, a license-holder badge.
   Smallest useful result: tasks 1, 2, 3 and 5.
2. **v2, guarded control.** Load, unload one, interrupt. License refusal,
   write secret, write log, confirm sheet. Unload-all behind type-to-confirm.
3. **Later.** Update model. Start-of-day "warm this model" shortcut. Push
   notice when a device stops answering. Runtime add-device form (needs a config
   writer and a reload; #68 already defers it).

Test for v2, before any code: a load from the page during a held license must
be refused. That test fails first, then passes.

## 7. Open questions (Teague's calls)

| # | Question | Recommended default |
|---|---|---|
| Q1 | Host: extend woollamad, or a separate TTt service? | Extend woollamad (option A). |
| Q2 | Do v2 writes ship at all, or stay read-only? | Ship v2 with the license refusal and a write secret. |
| Q3 | May woollamad read Slurm license state (needs Slurm client access on the router host)? | Yes, read-only. If the router host cannot, v2 stays blocked. |
| Q4 | Should a page action take the license while it runs? | No. Refuse when held; do not take. |
| Q5 | Is the phone reached over LAN only, or the tailnet too? | LAN first. Add the tailnet when the write secret exists. |
| Q6 | Does "unload all" belong on a phone? | Yes, behind type-to-confirm. Drop it if you prefer. |
| Q7 | Show the 2080Ti (`ollama/`) on the same page? | No. Tiiny devices only. |
| Q8 | Does the page need to treat the two units differently (the router README says one has a faulty NPU)? | Show a device note from config; no special logic. |

If no answer comes, the defaults apply and v1 proceeds.

## Not verified

- I read no device or router key file and called no device.
- Slurm license behaviour comes from `slurm/tests/test_conf.py` (count 1 each),
  not from a live `scontrol` call.
- The `/api/v1/models/*` routes come from `docs/device-api.md`, measured there
  on firmware 0.1.60. Load and stop behaviour on the other device is unmeasured.
