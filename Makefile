PY ?= python3
API_PORT ?= 8000
APP_PORT ?= 8501

.PHONY: api app app-embedded test eval mutations all

api:
	$(PY) -m uvicorn api.main:app --host 0.0.0.0 --port $(API_PORT)

app:
	API_URL=$${API_URL:-http://localhost:$(API_PORT)} $(PY) -m streamlit run app/streamlit_app.py --server.port $(APP_PORT)

app-embedded:
	env -u API_URL RUN_MODE=embedded $(PY) -m streamlit run app/streamlit_app.py --server.port $(APP_PORT)

test:
	$(PY) -m pytest -q

eval:
	$(PY) scripts/eval.py && $(PY) scripts/eval_modules.py

mutations:
	$(PY) -m tests.audit.mutations

all: test eval mutations
