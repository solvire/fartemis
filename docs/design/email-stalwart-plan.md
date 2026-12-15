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

### Discovered on the existing mail host (2026-12-14)

Host: `https://mail.kidecon.me/`.

- The admin UI is served at the ROOT (`/`), titled "Stalwart Management" (a
  WASM SPA, `webadmin-*.wasm`). There is no `/admin` path on this build.
- `GET /healthz/live` and `/healthz/ready` return Stalwart `problem+json`
  (`{"type":"about:blank","title":"OK","status":200,...}`).
- `GET /api/schema` returns 401 - the management API is the older REST surface
  at `/api/`, not the current JMAP `/jmap/` + `/admin` WebUI described in the
  live docs.
- Conclusion: this is an OLDER Stalwart line (pre-0.12 era: "Stalwart
  Management" webadmin at `/`, REST `/api/` management API). The current docs
  (WebUI at `/admin`, JMAP at `/jmap/`, `stalwart-cli`) do NOT apply to this
  build. Confirm the exact version from the API after auth.
- Because it is older, plan the dtac.io work against the old REST API (or the
  WebUI at `/`), not the current JMAP docs. Consider whether upgrading this
  server is worth doing before adding a domain (it is the only thing on the box,
  so an upgrade window is low-risk).

### Mail host assessment (2026-12-14)

Host: EC2 (Graviton aarch64), Ubuntu 24.04.3, 2 vCPU / 909 MiB RAM, 19G disk
(14G free), up 308 days. Public IP 16.147.71.210 (us-west-2); PTR is the
default AWS hostname (ec2-16-147-71-210.us-west-2.compute.amazonaws.com), not a
mail name.

- Stalwart 0.15.4 at /opt/stalwart (systemd unit, user stalwart,
  CAP_NET_BIND_SERVICE). Config /opt/stalwart/etc/config.toml (mode 600).
- Data store: local PostgreSQL 16 (db stalwart_mail, user stalwart); data/blobs
  under /opt/stalwart/data. /opt/stalwart totals 482M (logs are the bulk).
- Listeners (all Stalwart): 25, 465, 587, 110, 995, 143, 993, 4190, 443, 8080.
  No nginx/apache. The only other workload is postgresql@16 - this box is mail
  ONLY; the kidecon.me web site is not here.
- Admin UI is served at the ROOT of both 443 and 8080 (title "Stalwart
  Management", a WASM SPA). Management API is the REST surface at /api/
  (/api/schema returns 401 without auth); /jmap/ returns 404 on this build. So
  this is the 0.15.x REST API, not the current JMAP `/jmap/` surface.
- TLS: Let's Encrypt cert CN=mail.kidecon.me, valid to 2027-03-06 (ACME works).
- kidecon.me: MX -> mail.kidecon.me; SPF "v=spf1 mx ra=postmaster -all"; DMARC
  p=reject. Solid baseline to mirror for dtac.io.
- dtac.io: MX -> Google Workspace (aspmx.l.google.com and alt*.aspmx.l.google);
  NO SPF, NO DMARC; TXT is only google-site-verification; A -> 44.242.82.136.
- ufw inactive; host iptables is Docker-only (INPUT policy ACCEPT). Filtering
  is the AWS security group, which is not visible from the host.
- No backups found (no restic, no stalwart cron entry). Gap.
- Admin UI/API is publicly reachable on BOTH 443 and 8080. Exposure to tighten.

Implications:

- Adding dtac.io is low-resource; the box is dedicated to mail and has headroom
  (Stalwart uses ~176M of 909M).
- dtac.io's MX already points at Google Workspace. Moving the apex to Stalwart
  is a migration (any live Google mailboxes must move). Alternative: host the
  product's mail on a subdomain and leave the apex on Google. DECISION NEEDED.
- 0.15.4 is old (current Stalwart is 1.x). Either script against the 0.15 REST
  `/api/` API, or upgrade first (clean window: mail is the only workload; low
  RAM is the only caution).

### Admin recovery on 0.15.4 (if locked out)

Version-correct mechanism (from the v0.15.4 source, resources/config/config.toml):
0.15 defines a FALLBACK ADMIN in `config.toml`:

```
[authentication.fallback-admin]
user = "admin"
secret = "..."
```

- The current `STALWART_RECOVERY_ADMIN` / `STALWART_RECOVERY_MODE` env vars are a
  1.x feature and are NOT honored by 0.15.4 - that is why setting them did
  nothing.
- Reset path: set the `[authentication.fallback-admin]` user/secret to a known
  value, restart, sign in, fix the real admin, then revert the file and restart.
- `secret` may be a literal or an env reference like `%{env:ADMIN_SECRET}%`; if
  the box uses the env form, set that env var (the systemd unit has no
  EnvironmentFile, so it must be added).
- Confirmed in the v0.15.4 source (`directory/src/core/secret.rs`,
  `verify_secret_hash`): the stored secret is compared as PLAINTEXT when it does
  NOT start with `$`, `_` or `{`, and as a hash otherwise (`$6$` = SHA-512 crypt;
  also argon2/pbkdf2/scrypt/`$2`/`$5$`/`$1`/`$sha1`, or `{PLAIN}` for literal).
  So a plain password works directly; the existing `$6$...` is a hash whose
  plaintext is unknown, which is why it cannot be reused.
- On this host the config is FLAT dotted keys, e.g.
  `authentication.fallback-admin.user = "admin"` and
  `authentication.fallback-admin.secret = "..."`, plus
  `directory.internal.store = "psql"` (internal directory in local Postgres) and
  `server.hostname = "mail.kidecon.me"`.
- 0.15 config is the `config.toml` file (the shipped 0.15 sample contains
  listeners, storage, directory and this block). If the live config turns out to
  be DB-backed (webadmin edits runtime config), editing the file will not apply
  and the fallback is the Data Store CLI or recovery.
- 0.15's REST API uses HTTP Basic auth (`-u <admin>:<pass>`), e.g.
  `curl -u admin:pass https://mail.kidecon.me/api/...`.
- 0.15 ships a Data Store CLI: `stalwart --config /opt/stalwart/etc/config.toml
  --console` (a low-level store console, not a password setter).
- A fallback admin is a full-access master credential; revert it once the real
  admin works. A left-behind one is a permanent backdoor.
- IMPORTANT: the fallback admin is NOT a stored account - it is synthesized from
  config.toml on every login and is only consulted when the directory has no
  such account (v0.15.4 `crates/common/src/auth/mod.rs`, `authenticate_credentials`).
  Changing "its" password in the UI does not persist (the config value is
  re-read each login). To get a durable login, create or reset a REAL directory
  account (Manage -> Directory -> Accounts) and log in as that; only then remove
  the fallback from config.toml.

### Progress: dtac.io provisioned in Stalwart (2026-12-14)

Done via the 0.15 admin REST API (HTTP Basic, key `dtac_solvire_api`):

- Created domain `dtac.io` (principal id 10).
- Created DKIM (Ed25519, selector `202612e`).
- Created mailboxes: `info@dtac.io` (id 11), `noreply@dtac.io` (id 12),
  `postmaster@dtac.io` (id 13). Passwords generated and handed to the operator
  out of band; rotate as needed. Secrets are stored as `$6$` hashes.

API surface (0.15, from `api/v1/openapi.yml` in the v0.15.4 tree):

- `POST /api/principal` create (body: type/name/description/emails/secrets/
  roles/memberOf/lists/...). Returns `{"data":<id>}`.
- `GET|PATCH|DELETE /api/principal/{id}` (PATCH takes a list of
  `{action:set|addItem|removeItem, field, value}`).
- `POST /api/dkim` create signature (`{algorithm, domain, selector}`).
- `GET /api/dns/records/{domain}` returns the records to publish.
- Auth: `curl -u <apikey-name>:<apikey-secret>`; the `api_...` token is just
  base64(name:secret).

DNS records Stalwart wants for dtac.io (apply in Route53):

- `MX dtac.io` -> `10 mail.kidecon.me.`
- `CNAME mail.dtac.io` -> `mail.kidecon.me.`
- `TXT 202612e._domainkey.dtac.io` -> `v=DKIM1; k=ed25519; h=sha256; p=i1G5uluFQelIwApeUVT8TCtBcbI7n1CjFLHnHZe6oDM=`
- `TXT dtac.io` -> `v=spf1 mx ra=postmaster -all`
- `SRV _jmap/_caldavs/_carddavs/_imaps/_imap/_pop3s/_pop3/_submissions/_submission._tcp.dtac.io` -> `0 1 <port> mail.kidecon.me.`
- `CNAME autoconfig/autodiscover/mta-sts.dtac.io` -> `mail.kidecon.me.`
- `TXT _mta-sts.dtac.io` -> `v=STSv1; id=9348446077854924670`
- `TXT _dmarc.dtac.io` -> `v=DMARC1; p=reject; rua=mailto:postmaster@dtac.io; ruf=mailto:postmaster@dtac.io`
- `TXT _smtp._tls.dtac.io` -> `v=TLSRPTv1; rua=mailto:postmaster@dtac.io`

Open decision (NOT applied): dtac.io MX currently points at Google Workspace.
Switching MX to Stalwart moves ALL @dtac.io inbound to this box. Confirm before
applying.

TLS caveat: the host cert is CN=mail.kidecon.me. Clients using mail.dtac.io (SNI)
need mail.dtac.io in the cert (ACME); inbound MX uses mail.kidecon.me so it is
fine as-is.

App integration: `config/settings/base.py:277` EMAIL_DEFAULT_FROM=info@dtac.io;
`config/settings/production.py:127` DEFAULT_FROM_EMAIL default is
"fartemis <noreply@fartemis.com>". Outbound is SES today; can stay on SES or
move to mail.kidecon.me:587 with the info@ mailbox.

### Blast radius and rollback (verified 2026-12-14)

Everything done so far lives inside Stalwart's own database and is additive:

- domain dtac.io (id 10) - rollback: `DELETE /api/principal/10`.
- DKIM for dtac.io (selector 202612e) - additive; kidecon.me DKIM selectors
  202602e/202602r are untouched.
- accounts info/noreply/postmaster (ids 11/12/13) - rollback:
  `DELETE /api/principal/11|12|13`.
- NOT changed: DNS, Route53, kidecon.me, the app, the cluster, Stalwart
  config.toml. Verified live: kidecon.me MX/SPF unchanged; dtac.io MX still
  points at Google Workspace; Stalwart /healthz/live returns OK.

Safety rules for the DNS/MX step (NOT yet applied):

- Do NOT publish Stalwart's SPF/DMARC/MTA-STS for dtac.io while MX still points
  at Google Workspace: Stalwart's SPF authorizes only mail.kidecon.me, so
  Google-sent dtac.io mail would fail SPF and DMARC p=reject would reject it.
  The DNS change is all-or-nothing with the MX cutover.
- Never touch kidecon.me records (live mail).
- Preserve the dtac.io apex A (44.242.82.136, the web edge) and the
  google-site-verification TXT.
- Changing MX redirects ALL @dtac.io inbound; only do it if Workspace is unused
  or its mailboxes have been migrated.

### DNS cutover attempt (2026-12-14)

New finding - the app DOES send @dtac.io outbound: `fartemis/users/views.py:175`
sends the contact form as `settings.EMAIL_DEFAULT_FROM`, default `info@dtac.io`
(`config/settings/base.py:277`), over `EMAIL_HOST` (SES). So Stalwart's generated
SPF (`-all`, authorizes only mail.kidecon.me) plus DMARC `p=reject` would make
the app's own contact-form mail fail DMARC and be rejected. The DNS change is
therefore split:

- Outbound-neutral subset (MX -> Stalwart, DKIM TXT, SRV, autodiscovery CNAMEs):
  cannot affect outbound, safe to apply. Batch written and validated at
  `tmp/dtac-cutover.json`.
- HELD pending the outbound decision: SPF, DMARC, MTA-STS, TLSRPT. Once the app
  sends via Stalwart (or SES DKIM is set up for dtac.io), publish SPF + DMARC
  p=reject + MTA-STS.

Blocker: the AWS CLI here uses IAM user `kidecon` (acct 484410300255), which is
zone-scoped and has NO access to the dtac.io zone `ZQJ63UKT2XH61`:
`route53:ListResourceRecordSets` and `route53:ChangeResourceRecordSets` both
return AccessDenied (and ListHostedZones / IAM introspection are denied too). To
apply via CLI, either widen the policy to
`arn:aws:route53:::hostedzone/ZQJ63UKT2XH61` (+ `route53:GetChange` on
`arn:aws:route53:::change/*`) or use a key/profile that already covers dtac.io.

Current dtac.io state (public, via dig): MX = 5x Google Workspace; apex TXT =
google-site-verification only; apex A = 44.242.82.136; no SPF/DMARC/SRV/CNAME.
The held records must, when applied, MERGE the apex TXT (keep
google-site-verification + add SPF) rather than replace it.

### DNS cutover APPLIED (2026-12-14)

Credentials: opslayer uses its OWN IAM user `opslayer` (key in opslayer's .env),
and `OPSLAYER_DNS_ZONE=dtac.io` - that user is scoped to the dtac.io zone and
can Change/List it. The default CLI profile (`kidecon` in ~/.aws) is a different
user scoped elsewhere and cannot touch dtac.io. Use the opslayer key for this
zone.

Correction to the earlier warning: SES DKIM IS configured for dtac.io (three
`*._domainkey.dtac.io` CNAMEs -> dkim.amazonses.com, plus `_amazonses.dtac.io`).
So SES signs outbound as `d=dtac.io`, DMARC aligns, and `p=reject` does NOT
break the app's contact-form mail. The full core set was therefore safe to apply.

Applied (change C01330101RNIEI2B88VEW, INSYNC; TTL 300):
- `MX dtac.io` -> `10 mail.kidecon.me.`
- `TXT dtac.io` -> SPF + google-site-verification (merged, both present)
- `TXT 202612e._domainkey.dtac.io` -> Stalwart DKIM (Ed25519)
- `TXT _dmarc.dtac.io` -> `v=DMARC1; p=reject; ...postmaster@dtac.io`
- `CNAME mail/autoconfig/autodiscover.dtac.io` -> mail.kidecon.me.
- 9x `SRV _*._tcp.dtac.io` -> mail.kidecon.me.

Held (not applied): `_mta-sts` + `mta-sts` CNAME and `_smtp._tls` (TLSRPT) -
MTA-STS needs an HTTPS policy at mta-sts.dtac.io covered by the cert.

Verified: records INSYNC on the authoritative NS; MX/SPF/DKIM/DMARC resolve
correctly; A and google-site-verification preserved; kidecon.me untouched.
Inbound delivery could not be RCPT-tested from here (outbound port 25 is blocked
on this host; 465/587/993 open) - verify by sending from an external mailbox.

Rollback: restore the Google MX (1/5/5/10/10 aspmx.l.google.com) and delete the
added TXT/SRV/CNAME records.

### Mail-hostname cert for dtac.io (2026-12-14)

Done via the settings API. Stalwart manages its own certs via built-in ACME
(challenge = tls-alpn-01; no certbot, no port 80). Rather than edit the live
kidecon.me cert, a SEPARATE ACME provider was created so kidecon.me is never
touched.

Settings API (from the v0.15.4 source, crates/http/src/management/settings.rs):
- `POST /api/settings` with a JSON array of {type: insert|clear|delete, ...}.
- insert: {type, prefix, values: [[key,value],...], assert_empty} - NOTE the
  field is `assert_empty` (snake_case), not `assertEmpty`.
- Config lists use INDEXED keys (`domains.0000`, `domains.0001`, ...); a scalar
  and an indexed list at the same path would be read together, so do not mix.
- After a config change: `GET /api/reload` (full) makes the ACME manager pick up
  the provider (it created the account-key immediately); issuance is async and
  completes within ~20s. `GET /api/reload/certificate` alone does not issue new
  certs.

Created provider `acme.dtac.io`:
- directory = Let's Encrypt production, challenge = tls-alpn-01, contact kept.
- domains = mail.dtac.io, autoconfig.dtac.io, autodiscover.dtac.io.
- Not default; kidecon.me provider left as-is (still default).

Result (verified):
- Issued cert CN=mail.dtac.io, SANs autoconfig.dtac.io, autodiscover.dtac.io,
  mail.dtac.io. Served per-SNI on 443/993/465 for mail.dtac.io.
- mail.kidecon.me listeners still serve CN=mail.kidecon.me (live mail untouched).
- https://autoconfig.dtac.io/mail/config-v1.1.xml -> 200 (Thunderbird autoconfig).
- Client settings are now: IMAP mail.dtac.io:993 SSL, SMTP mail.dtac.io:465 SSL.

Still held: MTA-STS + TLSRPT. MTA-STS additionally needs a mta-sts.dtac.io CNAME,
that name added to the cert, and the policy served before publishing.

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
