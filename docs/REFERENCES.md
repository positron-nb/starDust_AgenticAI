# References

1. Google. *Agent Payments Protocol (AP2)*, specification v0.2 and Python samples. https://github.com/google-agentic-commerce/AP2 (Apache-2.0). Pages read: README, `docs/ap2/specification.md`, `docs/ap2/payment_mandate.md`, `docs/ap2/checkout_mandate.md`, `code/samples/python`. Accessed 23 Nov 2026.
2. E. Debenedetti, J. Zhang, M. Balunović, L. Beurer-Kellner, M. Fischer, F. Tramèr. *AgentDojo: A Dynamic Environment to Evaluate Prompt Injection Attacks and Defenses for LLM Agents.* NeurIPS 2024 Datasets & Benchmarks Track. arXiv:2406.13352. Code: https://github.com/ethz-spylab/agentdojo (MIT).
3. E. Wang, Z. Shafiq, Y. Vekaria. *FP-Agent: Fingerprinting AI Browsing Agents.* arXiv:2605.01247, May 2026. Preprint.
4. V. Choudhary, L. Schmidt, A. Z. Kenntner, F. Skhab, M. Osswald, J. Ernstberger. *What Does It Take to Detect an AI Agent? Minimal Feature Sets for Behavioral Detection under Browser Automation.* arXiv:2607.26935, July 2026. Accepted at North East AI Agents Day 2026 (workshop).
5. E. A. Lopez-Rojas, A. Elmir, S. Axelsson. *PaySim: A financial mobile money simulator for fraud detection.* EMSS 2016. https://github.com/EdgarLopezPhD/PaySim (GPL-3.0). Not used in v1.
6. IEEE-CIS / Vesta. *IEEE-CIS Fraud Detection* (Kaggle competition). https://www.kaggle.com/competitions/ieee-fraud-detection. Not used and not redistributed.
7. OWASP GenAI Security Project. *OWASP Top 10 for Agentic Applications 2026.* https://genai.owasp.org/top-10-for-agentic-applications-2026/
8. OWASP GenAI Security Project. *Securing Agentic Applications V2: A Builder & Defender's Guide.* 10 Nov 2026. https://genai.owasp.org/resource/securing-agentic-applications-v2/
9. P. M. Fitts. *The information capacity of the human motor system in controlling the amplitude of movement.* J. Exp. Psychology, 1954. Used for the human pointer motor model.
10. T. Flash, N. Hogan. *The coordination of arm movements: an experimentally confirmed mathematical model.* J. Neuroscience, 1985. The minimum-jerk trajectory used for the human pointer model.
11. S. M. Lundberg et al. *From local explanations to global understanding with explainable AI for trees.* Nature Machine Intelligence, 2020. TreeSHAP, used through LightGBM `pred_contrib`.
12. D. J. Bernstein et al. *High-speed high-security signatures* (Ed25519), 2012. Implemented with the `cryptography` package.
13. Perfios × IIT Bombay Techfest. *Agentic AI in BFSI: Hackathon 2026*, problem statement (13 pp.).

14. Qwen Team. *Qwen3* (Qwen3-8B) and *Qwen2.5-Coder* (Qwen2.5-Coder-7B-Instruct) open-weight models, used as real LLM agents in the attack test via Ollama (https://ollama.com).

Software (all open source): FastAPI, Pydantic, scikit-learn, LightGBM, CatBoost, cryptography, NumPy, pandas, React, Vite, Tailwind CSS, Recharts, lucide-react, Ollama.

**Paid or closed APIs:** none are used by the solution, the dataset or the evaluation. The repository was built with the help of an AI coding assistant (declared for transparency). It is not part of the submitted system.
