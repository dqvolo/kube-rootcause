# kube-rootcause: agentic root cause diagnosis

Detects a failure and diagnoses **what** broke, **where** and **why**, with confidence and evidence. A human approves the result or sends it back.

## Setup (PowerShell)

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env    # add GOOGLE_API_KEY, and optionally GROQ_API_KEY
```

## Real minikube or kind cluster

```powershell
minikube start
kubectl apply -f broken.yaml
cd src
python cluster.py
```

## Simulated data pipeline (from `src`)

```powershell
python rca.py run rename     # or: nulls
python rca.py investigate
```

## Limits

- The agent's tools only read. This is enforced in code.
- Confidence is the model's own estimate.
- The pipeline is simulated, and `broken.yaml` is a test pod.
- Logs are sent to the LLM providers, so use test data.
