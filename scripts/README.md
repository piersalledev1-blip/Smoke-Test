# Local development

1. Install frontend packages with npm install inside frontend/.
2. Create backend/.venv and install backend/requirements.txt.
3. Run scripts/run-local.sh for the split local development workflow.
4. The Tauri shell starts and health-checks the FastAPI process itself. In development it uses backend/.venv/bin/python when present; otherwise it looks for python3.
5. Packaged desktop builds must include a compatible Python runtime and backend dependencies. This has not yet been bundled or validated.
