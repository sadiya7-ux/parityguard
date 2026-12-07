# ParityGuard

Verified AI modernization of legacy COBOL code. Team **Latent Space**, CODERED'26 (Niveus Solutions, Track 01, PS 01).

ParityGuard translates COBOL to Python, runs both versions on the same test inputs, repairs mismatches, and reports `VERIFIED` only if the result also holds on held-out records. Otherwise the module is flagged `UNVERIFIED` for human review.

## Team
- Sadiya: pipeline, Docker, integration
- Tanu Shree: GnuCOBOL runner, typed diff, seeded-fault tests
- Arbaaz Ahmed: Gemini prompts, baselines A and B
- Touheed Salim Byakod: Streamlit UI, evidence report

## Folder map
- `cobol/` COBOL sources and compiled output
- `generator/` test input generator
- `llm/` Gemini prompts and client
- `pipeline/` repair loop and sandbox
- `ui/` Streamlit reviewer UI and dashboard
- `data/` inputs, samples, results
- `docker/` Dockerfiles

## Setup
1. Clone the repo, then create a virtual environment: `python -m venv .venv`
2. Activate it (Git Bash): `source .venv/Scripts/activate`
3. Install: `python -m pip install -r requirements.txt`
4. Copy `.env.example` to `.env` and add your own Gemini API key. Never commit `.env`.

## How to run
(To be filled in when the pipeline is ready.)

## Credits
COBOL sources come from AWS CardDemo (Apache-2.0).