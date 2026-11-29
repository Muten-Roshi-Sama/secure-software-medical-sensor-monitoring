







1. System Architecture (Component Diagram)
Use for: The "Design" section of your report, and slide 2 of your presentation.


```mermaid
flowchart TB
    subgraph SENSOR["🔒 Sensor (provisioned keys)"]
        S["Sensor<br/>AES-GCM encrypt<br/>Ed25519 sign<br/>monotonic counter"]
    end

    subgraph UNTRUSTED["⚠️ Untrusted network"]
        P["Smartphone<br/>Untrusted relay<br/>No keys, no decrypt"]
    end

    subgraph HOSPITAL_EDGE["🏥 Hospital Edge<br/>Port 8443 · TLS-only"]
        I["Ingest API<br/>Decrypt · Verify · Replay check"]
    end

    subgraph HOSPITAL_CORE["🏥 Hospital Core<br/>Port 8000 · mTLS required"]
        A["Auth API<br/>JWT issue"]
        H["Doctor / Patient / Researcher API<br/>RBAC · Object-level auth"]
        L["Audit log<br/>SHA-256 hash chain"]
    end

    DB[("SQLite<br/>users · sensors<br/>measurements · audit_log")]

    subgraph TRUSTED["💻 Trusted clients<br/>(client certificates)"]
        D["Doctor laptop"]
        R["Researcher laptop"]
        PT["Patient phone app"]
    end

    S -->|"BLE (simulated HTTP)<br/>ciphertext only"| P
    P -->|"HTTPS/TLS<br/>ciphertext only"| I
    I --> DB
    I --> L

    D -->|"mTLS + JWT"| A
    D -->|"mTLS + JWT"| H
    R -->|"mTLS + JWT"| H
    PT -->|"mTLS + JWT"| H

    A --> DB
    H --> DB
    H --> L

    classDef trusted fill:#d4edda,stroke:#28a745
    classDef untrusted fill:#f8d7da,stroke:#dc3545
    classDef hospital fill:#cce5ff,stroke:#0066cc
    class S,D,R,PT trusted
    class P untrusted
    class I,A,H,L hospital


```

What this proves: Two-server split isolates ingestion traffic from the doctors' portal. Only trusted devices hold client certs. The phone never sees plaintext.

2. Trust Boundaries & Data Flow Diagram (DFD)
Use for: The threat model section. Shows where trust changes as data move


```mermaid
flowchart LR
    subgraph TB1["Trust Boundary 1: Sensor Hardware"]
        S["Sensor<br/>(trusted firmware)<br/>holds AES + Ed25519 keys"]
    end

    subgraph TB2["Trust Boundary 2: Patient-Controlled Phone<br/>— UNTRUSTED —"]
        P["Smartphone<br/>relay only"]
    end

    subgraph TB3["Trust Boundary 3: Hospital Perimeter<br/>— TLS termination —"]
        I["Ingest API<br/>(edge)"]
        H["Portal API<br/>(core)"]
    end

    subgraph TB4["Trust Boundary 4: Persistent Storage"]
        DB[("Database<br/>(at-rest keys via env)")]
        LOG[("Audit chain")]
    end

    S ==>|"encrypted + signed<br/>crosses TB1→TB2"| P
    P ==>|"opaque bytes<br/>crosses TB2→TB3"| I
    I ==>|"plaintext + audit row<br/>crosses TB3→TB4"| DB
    I ==> LOG
    H ==> DB
    H ==> LOG

    U1["🌐 Attacker on BLE"]:::threat -.->|"can sniff,<br/>cannot decrypt"| P
    U2["🌐 Attacker on Internet"]:::threat -.->|"can sniff,<br/>cannot forge sig"| I
    U3["👤 Malicious patient<br/>with stolen phone"]:::threat -.->|"no keys →<br/>cannot inject"| P

    classDef threat fill:#f8d7da,stroke:#dc3545,color:#721c24
```










