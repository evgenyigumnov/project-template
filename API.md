# API

This is the canonical API contract. `architector` designs and records new or materially changed API boundaries and agreed contracts here before implementation. `backend-developer` confirms feasibility and keeps the documented contract aligned with server behavior. Coordinate client integration with `frontend-developer`, authentication and authorization with `security-engineer`, and data boundaries with `database-developer` when affected.

Mark each contract detail as `Proposed` (design in progress), `Approved` (confirmed by requirements and the relevant API owners before implementation), or `Implemented` (matches current code). In the current template, specific routes and the transport have not yet been defined; do not treat examples or future sections as implemented behavior.

## Overview

- API purpose: to be defined together with the application's requirements.
- Base URL, transport, and version: not yet defined.

## General Rules

For each endpoint, document its status, method and path, purpose, authorization requirements, request parameters and body, successful responses, errors, and compatibility constraints. Specify values only after they have been confirmed by the implementation or requirements.

## Authentication and Authorization

Not yet defined. After selecting a mechanism, describe the identity model, access requirements, and behavior when access is denied here, consulting `SECURITY.md`.

## Request and Response Formats

Not yet defined. Record the accepted formats, validation rules, pagination, and date representation if they are introduced in the project.

## Errors

Not yet defined. For each error type, specify the HTTP status (if applicable), a stable code, and a client-safe description. Do not include secrets or internal data in responses.

## Endpoints

| Status | Method | Path | Access | Purpose |
| --- | --- | --- | --- | --- |
| — | — | No endpoints documented yet | — | — |

## Compatibility and Changes

Before releasing the API, define versioning and client support rules. Coordinate incompatible changes with consumer owners and document them here before implementation.
