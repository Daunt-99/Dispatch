# Free web hosting on Render

Live app: **[Dispatch](https://dispatch-route-optimizer.onrender.com/)**.
The service is deployed in Ohio on the Free instance type, with deployment after
CI checks pass and `/api/health` as its health check. The initial Docker release
was verified on October 5, 2026: healthy Python/OR-Tools backend, business search
dropdown, and a proven optimal ten-stop Chicago route (53.8 minutes driving
versus 107.5 in entered order). That initial release had 104 passing Python tests. The landing/demo/performance update has 131 passing Python tests, 12 Node helper cases, clean Ruff/mypy checks, and 95.13% branch-inclusive coverage; see [validation](../VALIDATION.md) for deployment and CI status.

Dispatch needs a Python server for the native OR-Tools solver. The repository's
`render.yaml` creates one **free Docker web service**, with no paid database,
disk, or regional routing services. It uses the existing public OSRM and Photon
providers for real road times and location search. Hosting changes neither the
solver's guarantees nor its explicit provider and feasibility errors.

## Deploy

1. Sign in to [Render](https://dashboard.render.com/) and verify your email.
2. Connect GitHub and allow Render access to this repository. When installing
   its GitHub app, select only `dispatch-route-optimizer` if possible.
3. Create a Blueprint from this repository and its `main` branch. Review that
   the web service says **Free** before deploying. Alternatively create a Docker
   web service with the same settings from `render.yaml`.
4. Render builds the Docker image, checks `/api/health`, and supplies an HTTPS
   `onrender.com` address. Test **Load sample route** after the service is live.

The container listens on Render's `PORT`, or 8000 when unset (local Compose).
The blueprint deploys new commits after their GitHub checks pass. No separate
frontend host is needed. Public health checks do not call road providers.

## Free-plan limits

Render's [free services](https://render.com/docs/free) sleep after 15 minutes
without inbound traffic. Waking usually takes about a minute. Free services have
limited CPU and memory; an OR-Tools search may run out of its time budget and
return an explicitly unproven result or 503. Do not treat hosted results as
guaranteed optimal unless the result labels them as verified.

The workspace has a shared monthly allowance of 750 free instance hours and
limits for outbound bandwidth and build minutes. Free services may be suspended
for high outbound traffic. Do not add payment details or upgrade services for a
free-only setup. If your account already has a payment method, review its usage
and spending controls: the free instance type alone does not guarantee every
account-level overage is free. No paid add-ons are needed by this configuration.

Public OSRM, Photon, and map tiles have their own limits and no availability
guarantee. This is suitable for a small demo, not a busy delivery operation.
The Luxembourg [self-host stack](SELF_HOST.md) is a separate deployment and is
not provisioned here.

Plans remain in each browser's local storage. A hosted origin cannot read your
localhost plan: use **Save plan** locally and **Load plan** on the hosted site.
Anyone with the public URL can use the demo unless `DISPATCH_API_KEY` is set in
Render's environment settings; see [backend access](DETAILS.md#backend-access).
The built-in per-process limiter remains enabled. Behind a proxy, clients may
share a limit unless a trusted gateway forwards their addresses correctly.

## External health check / uptime pinger

Use an HTTPS **GET** to `https://dispatch-route-optimizer.onrender.com/api/health`. Expect HTTP 200 and JSON `{"status":"ok",...}`. This endpoint is public even when `DISPATCH_API_KEY` is configured, bypasses API rate limiting, and checks the application process rather than contacting OSRM or Photon. A healthy process does not guarantee provider availability. Never use `/api/optimize` as an uptime probe: it consumes solver/provider resources.

An external monitor can check every 5–15 minutes with a timeout allowing roughly 90 seconds for a cold start. Frequent probes may keep the free service awake and consume the shared free-instance hours; they do not remove free-tier limits or ensure availability. No monitor, paid upgrade or addon was created by this change. The landing is `/`; the planner is `/app`. Try a normal page or health request first when the host has been idle.
