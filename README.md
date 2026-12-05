# ReqTrack

**CENG413 – Software Quality Standards · Term Project**

ReqTrack is a requirements, sprint and test tracking application. It brings the
work of the three main roles of a software team into a single place:

- **Project Manager (PM):** creates projects, epics and sprints.
- **Business Analyst (BA):** writes functional requirements and their acceptance criteria.
- **QA Engineer (QA):** writes test cases linked to requirements, defines ordered
  test steps, runs the tests and records the results.

The application is deployed on the **VibeHub** platform.

---

## Team

| Name | Student ID |
|---|---|
| İskender Burak Kılıç | 230212055 |
| Bircan Bektaş | 220212007 |
| Berat Yaylacı | 230212056 |
| Melike Çetin | 220218024 |
| Yeşim Köşebaşı | 220212053 |

---

## Features

The application covers the 24 required features (FR-01 … FR-24) in five groups:

1. **Project & Epic management** – projects, epics and their relations.
2. **Requirements** – functional requirements with acceptance criteria.
3. **Test cases** – test cases linked to requirements, with ordered steps.
4. **Sprints** – planning requirements and work into sprints.
5. **Test execution & live status** – test runs, step results and live status.

### Status rules

| Level | Rule |
|---|---|
| Test case | Any step **fails** → test **failed** · all steps **pass** → test **passed** |
| Requirement | All linked tests **passed** → **verified** · any test **failed** → **failed** · some tests **not run** → **waiting** |

---

## Engineering principles

- **Stateless** application; all data is stored in the VibeHub database.
- Container runs as a **non-root** user on a **pinned** base image.
- All configuration comes from **environment variables**.
- **Health endpoints** and **resource limits** are defined.
- **Unit tests** and a CI pipeline with security checks
  (secret scan, SAST, SCA, image build, image scan).

---

## Tech stack

_To be decided._

## How to run

_To be added._

## Project structure

_To be added._
