






```flowchart TD
subgraph SENSOR["Sensor — Trusted"]
    M["Medical measurement + sequence number"]
    E["AES-GCM authenticated encryption"]
    KS["Unique sensor key"]
    M --> E
    KS --> E
end

subgraph PHONE["Smartphone — Untrusted"]
    R["Forward encrypted packet"]
end

subgraph HOSPITAL["Hospital"]
    V["Verify authentication tag and reject replays"]
    K["Secure key storage"]
    B["Backend — enforce access policies"]
    DB[("Encrypted medical database")]
    A["User authentication"]
    Q["Research data anonymisation"]
    L["Separate audit service"]
end

E -->|"Sensor ID, nonce, ciphertext and tag"| R
R -->|"Forward unchanged packet"| V
K --> V
V -->|"Valid, previously unseen measurements only"| B

B -->|"Store protected records"| DB
DB -->|"Retrieve protected records"| B

P["Patient"] --> A
D["Doctor"] --> A
O["Researcher"] --> A
A -->|"Verified user identity"| B

B -->|"Own medical history only"| P
B -->|"Assigned patients only"| D
B -->|"Authorised research data"| Q
Q -->|"Anonymised results only"| O

B -->|"Audit every sensitive read and write"| L
L --> C["Independently protected audit checkpoint"]
```

