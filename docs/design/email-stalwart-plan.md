# Email hosting for dtac.io: Stalwart in the cluster - feasibility and plan

Status: PLANNING ONLY. No implementation, no cluster changes. Written 2026-12-14.

Goal: give dtac.io a real email service (Stalwart, https://stalw.art/) hosted
in the home k3s cluster, alongside the existing Traefik + frp edge.

## TL;DR

- Stalwart as a container in the cluster: yes, it runs fine (needs a PVC and a
  plain ClusterIP Service; it does NOT go through Traefik).
- Inbound mail to dtac.io delivered INTO the cluster: no, not with the edge as
  it is today. The Traefik + frp path is HTTP-only and the home line has no
  public inbound.
- Email is not HTTP. Traefik (an L7 HTTP reverse proxy) and the frp tunnel
  (which today only renders `type = "http"` vhost proxies) cannot carry
  SMTP/IMAP as configured. To make inbound mail work you must extend the tunnel
  to raw TCP, open mail ports at the edge hub, and add MX/SPF/DKIM/DMARC DNS.
- Recommendation: add dtac.io as a second hosted domain on the EXISTING Stalwart
  EC2 that already serves kidecon.me (Option D). That box already accepts
  inbound mail, so it sidesteps the entire tunnel/TCP/port-25 problem. Keep SES
  for outbound if desired. Fall back to the in-cluster build (Option A) only if
  mail must live in the home cluster, and to SES inbound (Option C) if only
  app-level inbound is needed. See Options.

## What the current edge actually is (evidence)

The public path is not the cookiecutter Traefik in this repo. In production the
cluster runs:

- k3s on node00/node01 (home), ArgoCD GitOps, Traefik ingress in `kube-system`
  (`deploy/README.md`).
- Public edge = a dial-out tunnel: in-cluster `frpc` (`default/frpc`) connects
  OUT to an edge hub (EC2 t4g.small, 44.242.82.136) running `frps`; the hub
  terminates TLS (nginx + certbot) and forwards HTTP to Traefik
  (`deploy/README.md`, `docs/checkpoints/20261214-dtac-io-cutover.md`).
- Routes are created with `opslayer network tunnel-upsert ...` and only ever
  render HTTP proxies: `opslayer/.../operations/tunnel/frp.py` emits
  `[[proxies]] type = "http"` with `customDomains` + `hostHeaderRewrite`.
  There is no TCP proxy support in the provider.
- The hub config is HTTP too: "nginx owns 80/443; frps `vhostHTTPPort = 8080`"
  (mallow `deploy/mallow-dtac.md`, "Hub edge steps").
- Only 80 and 443 are forwarded. The home cluster has no inbound ports open;
  the tunnel dials out.

Relevant file references:
- `compose/production/traefik/traefik.yml` - cookiecutter Traefik: entryPoints
  web:80, web-secure:443, flower:5555; HTTP routers only. (This is the local
  compose stack, NOT the live k3s edge, but it shows the HTTP-only assumption.)
- `deploy/README.md:46` - "Public routing (how dtac.io reaches the cluster)".
- `opslayer/src/opslayer/operations/tunnel/frp.py:71-91` - the `_proxy_block`
  that hardcodes `type = "http"`.
- `opslayer/src/opslayer/operations/dns/route53.py:24-35` - `infer_record_type`
  only yields A / AAAA / CNAME; MX and TXT are not modeled, and `upsert` writes
  a single value.

## Why email is different from the web path

```mermaid
flowchart LR
  subgraph today [Today: HTTP only]
    B[Browser] -->|443| HUB[Edge hub EC2<br/>nginx 80/443 + frps]
    HUB -->|frp http vhost| FRPC[frpc in cluster]
    FRPC --> TRAEFIK[Traefik]
    TRAEFIK --> APP[fartemis]
  end
  subgraph mail [Email needs]
    MX[Remote MTA] -->|TCP 25| MXHUB[Public MX host]
    MXHUB -->|raw TCP, own TLS| STAL[Stalwart]
    STAL --> STORE[(mail store PVC)]
    STAL -->|submission| SES[AWS SES]
  end
```

- Traefik is L7 HTTP. SMTP (25/465/587), IMAP (143/993) and ManageSieve (4190)
  are raw TCP with their own TLS; they never enter Traefik's HTTP routers.
- Inbound mail requires the MX host to accept TCP/25 from arbitrary internet
  senders. The cluster cannot: no public inbound, only a dial-out tunnel.
- The tunnel carries only what frpc is told to carry; today that is HTTP vhosts.
- Home line is residential: `byzantinela/README.md` records the operator's own
  finding - "residential IPs cannot do direct-to-MX". So the MX must be the
  public edge hub, not the home IP.

Conclusion: the email service does not reuse the proxy path at all. It needs a
parallel, TCP-capable ingress on the hub plus a tunnel that can forward TCP.

## Placement options

A. Stalwart in-cluster; extend frp to TCP proxies; hub forwards mail ports into
   the tunnel. Keeps mail data in the cluster (the operator's stated intent).
   Requires: opslayer TCP-proxy support, hub SG + frps TCP proxies, port-25
   unblock, MX/DNS, mail TLS. Most work; most control.
B. Stalwart on the edge hub (EC2) with the mail store local to the hub; cluster
   apps reach it over the tunnel/VPN. Not "in the cluster"; splits data off the
   home store; simplest inbound (MX is already the hub's public IP). Good
   fallback if the tunnel/TCP work is unwanted.
C. App-inbound only, no mailboxes: use SES inbound (SES receives -> S3/Lambda)
   to feed the Django app (contact form, email verification). No IMAP, no
   Stalwart. Cheapest if the goal is "the product can receive mail" rather than
   "we host mailboxes".
D. Add dtac.io as a second hosted domain on the EXISTING Stalwart instance
   (the public EC2 that already serves kidecon.me mail). Stalwart is
   multi-domain by design: add the domain, create mailboxes/aliases, add
   MX/SPF/DKIM/DMARC for dtac.io, and issue a cert covering the mail hostname.
   No cluster, tunnel, TCP, or port-25 work at all.

Recommended: D. Fall back to A only if mail must be stored in the home cluster,
or C if only app-level inbound is needed.

### Option D in detail (why it wins)

Evidence: the kidecon.me host is a public bare-metal EC2
(`kidecon/source/kidecon/deployment/prod/nginx/README.md`) running systemd
gunicorn + nginx + local Postgres, and it previously served dtac.io itself
(removed 2026-11-23, moved to the frp edge). The operator reports Stalwart runs
there for kidecon.me mail and that box is otherwise dedicated to it.

Why it beats the in-cluster build:

- It already accepts inbound mail on 25, so the AWS port-25 throttle is already
  resolved for that box and the sending/PTR reputation is already established.
- Stalwart already runs and terminates mail TLS there; adding a domain is a
  config + mailbox step, not a new deployment.
- Zero new workstreams: no frp TCP proxies, no hub SG changes, no in-cluster
  PVC/backups, no ArgoCD Application, no mail cert automation in the cluster.
- dtac.io already has history on this host, so the Route53/zone work is familiar.

Trade-offs to accept:

- Mail data lives on the EC2, not the home cluster (it is the mail service's own
  host, so this is normal).
- Shared fate and sending reputation with kidecon.me: an incident or reputation
  hit on that IP affects both domains. Fine for a small setup.
- Single-box SPOF; needs the same backup/restore rigor as kidecon.me mail.
- Confirm the exact mail host/MX target and that the Stalwart instance is on the
  host the operator means (the kidecon.me web host vs a separate mail EC2).

What still has to happen for dtac.io (all small):

1. Add domain dtac.io in Stalwart; create mailboxes/aliases (info@, noreply@,
   admin@, etc.).
2. TLS: ensure the mail hostname cert covers dtac.io (ACME).
3. Route53: MX for dtac.io -> the mail host; SPF; DKIM TXT (Stalwart selector);
   DMARC TXT. (opslayer route53 provider lacks MX/TXT today - do it in the
   console or extend the provider.)
4. Outbound choice: keep SES as the smarthost/relay for dtac.io (recommended,
   SPF already set up), or send direct from the EC2 (then SPF must include the
   EC2 IP and DKIM must be published for dtac.io).
5. fartemis Django: keep SES for outbound; point any inbound (IMAP) at the mail
   host. No change needed for send-only.

### Admin surface: no SSH needed (from Stalwart docs, 2026-12-14)

Stalwart keeps its whole configuration as objects in its data store, and every
management operation goes through ONE interface: the JMAP management API at
`/jmap/` (HTTP + JSON). Three tools drive it, so adding a domain and accounts
does not require SSH:

- WebUI (browser): admins at `https://<mailhost>/admin`, users at `/account`.
  Served by the server itself. Add the dtac.io domain and create mailboxes here.
- CLI (`stalwart-cli`): for scripts and declarative deployments, with an
  interactive console and IaC plan files (`apply`, idempotent plans, snapshot/
  export). Same JMAP API under the hood, so it can be run against the server
  without an interactive shell.
- Direct JMAP calls to `/jmap/` from any program (schema reference per object).
  The server also exposes read-only `/api/` endpoints (e.g. `/api/schema`) that
  the WebUI and CLI use; config changes still go through `/jmap/`.

Relevant bonus: Stalwart can manage DNS automatically (Cloudflare, Route53,
Google Cloud DNS, others), including automated DKIM generation/rotation and
SPF/DMARC publication - useful because dtac.io is on Route53.

SSH is only needed for host-level work: installing/upgrading the server,
OS firewall/security-group changes, and initial bootstrap. Adding a domain,
mailboxes, DKIM/DNS, and TLS for dtac.io is WebUI/API/CLI work.

## Workstreams (for option A)

1. Tunnel TCP support (code, opslayer). Extend the frp provider to render
   `[[proxies]] type = "tcp"` blocks with `remotePort`, alongside the existing
   http blocks. Add tests. This is the crux change and lives in a public repo
   (keep it topology-free).
2. Edge hub prep (operator, on the hub). Open the EC2 security group inbound
   for 25/465/587/993/143/4190; add matching frps TCP proxies mapping each
   `remotePort` to the tunnel; request removal of AWS's default port-25
   throttle (both inbound and outbound are throttled on new accounts - this is
   a real gating item). nginx is not involved (mail is not HTTP).
3. Mail TLS. Stalwart terminates its own TLS, so certs must be issued for the
   mail hostname (e.g. mail.dtac.io) via ACME DNS-01 (the planned "Phase A+"
   wildcard upgrade referenced in the ingress manifests), not Traefik HTTP-01.
4. Stalwart manifests. Deployment + ClusterIP Service (the tunnel targets the
   Service, not Traefik) + PVC for the mail store (RWO local-path; pin the pod
   to a node so the volume stays put) + Secret (admin creds, DKIM key, SES SMTP
   creds). New ArgoCD Application entry in `applications.yaml`.
5. Outbound. Configure Stalwart's relay/submission to send via SES SMTP (587)
   with SES credentials. Django already sends through SES (anymail/SMTP in
   `config/settings/production.py`); it can stay on SES directly or relay via
   Stalwart.
6. DNS (Route53). MX for dtac.io -> the hub/mail host; SPF include SES; DKIM
   (Stalwart selector) + DMARC TXT. The opslayer Route53 provider must gain
   explicit MX/TXT support and multi-value records (or these are set by hand in
   the console).
7. Docs/ports policy. Record the mail ports and the tunnel TCP routes; note that
   NetworkPolicy is not enforced on this cluster (flannel), so port policy is
   documentation, not enforcement.

## Constraints and risks

- Residential ISP: inbound 25 to the home cluster is not viable; the hub must
  be the MX. Direct-to-MX from home is impossible (operator's own finding).
- AWS port 25: inbound 25 to the hub EC2 needs the port-25 restriction lifted
  (support case). Outbound 25 from the hub is also throttled; relaying outbound
  through SES sidesteps that.
- Deliverability: outbound through SES keeps SPF/DKIM/DMARC and a reputable
  sending IP; sending directly from the hub IP would need PTR/rDNS and IP
  warming. Inbound does not need PTR.
- Single small hub: a t4g.small also fronts all web sites; mail adds load and a
  shared reputation surface. Consider a dedicated mail edge vs sharing.
- Storage/backups: the mail store is node-pinned RWO with no backup today
  (fartemis has no mail backup story). Needs a backup/restore path.
- Cert lifecycle for the mail services is separate from the web certs.
- Do not try to route mail through Traefik; it will not work and adds confusion.

## Suggested phases

- Phase 0 (decision): mailboxes (IMAP/JMAP) or app-inbound only? If app-inbound
  only, pick option C and stop here.
- Phase 1: extend opslayer frp provider to TCP proxies + tests.
- Phase 2: hub prep (SG, frps TCP proxies, port-25 unblock, mail certs).
- Phase 3: Stalwart manifests + ArgoCD app + PVC + secrets.
- Phase 4: DNS (MX/SPF/DKIM/DMARC) via a route53 provider extension or console.
- Phase 5: cutover + verification (swaks inbound, dig MX, outbound deliverability
  test, mail-store backup drill).

## Open questions for the operator

1. Full mailboxes (IMAP/JMAP) or only inbound delivery to the app?
2. Keep SES for outbound? (recommended)
3. Is the t4g.small web hub acceptable as the MX, or a dedicated mail host?
4. Willing to file the AWS port-25 unblock support case?
5. Mail hostname (mail.dtac.io?) and which addresses/aliases are needed?
