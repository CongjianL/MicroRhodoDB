---
status: accepted
---

# Online identification runs on a server; the website stays static

Users identify queries in two ways, as at InterPro and UniProt: online, by submitting sequences on the website and
reading the verdicts there, or locally, by running the same identification on their own machine for batches. The
online path needs HMMER, DIAMOND, MAFFT and EPA-ng, which do not run in a browser, so it runs on an identification
server. This supersedes the "website stays server-free" consequence of ADR 0001; the rest of ADR 0001 stands. The
previous design (a Colab notebook writing a verdict file that the user then opened on the website) was rejected as
too many steps, and it sent sequences to Google anyway. An in-browser approximation was rejected because ADR 0001
requires the website's verdicts to equal the command line's.

## Consequences

- The website is still a static site. A small rented server in the United States (2 vCPU, 4 GB; cheaper than Hong
  Kong) serves it, together with the identification API on the same origin, under the project's own domain. Users
  are worldwide, including mainland China, where github.io is slow and Google Cloud is blocked; a VM from an ordinary
  provider stays reachable there, and a server outside mainland China needs no ICP filing. GitHub Pages keeps serving the
  same verified build as a mirror: if the server is down, the mirror still offers everything except online
  submission, and the data stay usable without any running service (`MAINTENANCE.md`). A server-rendered website was
  not considered necessary; nothing the site shows needs a server. A lab server was rejected because it could only be
  reached from inside the institution; a managed container service (Cloud Run) because asynchronous jobs would need
  extra storage and queue services and the server would no longer be one portable container.
- The server runs the same package, data bundle and container image that local users download; there is no
  server-only code path, so an online and a local identification against the same release are identical.
- The Colab notebook is retired.
- Amended 2026-12-09: the website no longer opens local verdict files. It offers one way in, submitting sequences;
  local identifications are read from the command line's own output (TSV for people, JSON for programs), decided
  after a review of the live site.
