# Call Center Analytics

End-to-end platform for call center quality analysis, ML-based quality prediction, and a RAG chatbot.

## Project Structure

```
call-center-analytics/
├── data/
│   ├── raw/            ← place original CSVs here
│   ├── processed/      ← pipeline output lands here
│   └── synthetic/      ← generated data
├── notebooks/
│   ├── cleaning.ipynb
│   └── eda_personas.ipynb
├── src/
│   ├── ingestion/      data_simulator.py
│   ├── pipeline/       cleaning · preprocessing · feature_engineering
│   ├── database/       db_connection.py · create_tables.sql
│   ├── api/            FastAPI app
│   ├── ml/             train_model.py · predict.py
│   └── genai/          RAG chatbot
├── dashboard/          Streamlit app
├── docker/             Dockerfile · docker-compose.yml
└── requirements.txt
```

## Quick Start

### 1. Install dependencies
```bash
pip install -r requirements.txt
```

### 2. Place raw data
Copy `call_center_labelled_2500.csv` into `data/raw/`.

### 3. Run the ETL pipeline
```python
import pandas as pd
from src.pipeline import run_pipeline

df = pd.read_csv("data/raw/call_center_labelled_2500.csv")
df_processed = run_pipeline(df, is_labelled=True)
df_processed.to_csv("data/processed/call_center_labelled_processed.csv", index=False)
```

### 4. Train the ML model
```bash
python src/ml/train_model.py --data data/processed/call_center_labelled_processed.csv
```

### 5. Start the API
```bash
uvicorn src.api.app:app --reload --port 8000
```

### 6. Launch the dashboard
```bash
streamlit run dashboard/streamlit_app.py
```

### 7. Docker (all services)
```bash
cd docker
docker-compose up --build
```
Services: API → http://localhost:8000 | Dashboard → http://localhost:8501

### 8. Generate synthetic data
```bash
python src/ingestion/data_simulator.py
```

### 9. RAG Chatbot (HuggingFace — no API key needed)
```bash
python src/genai/chatbot.py data/processed
```

To swap models, set env vars before running:
```bash
set HF_EMBEDDING_MODEL=sentence-transformers/all-MiniLM-L6-v2
set HF_LLM_MODEL=google/flan-t5-large
python src/genai/chatbot.py data/processed
```

## Environment Variables

| Variable        | Description                        | Default                                      |
|-----------------|------------------------------------|----------------------------------------------|
| `DATABASE_URL`  | PostgreSQL connection string       | `postgresql://postgres:postgres@localhost/call_center` |
| `OPENAI_API_KEY`| OpenAI key for the RAG chatbot     | —                                            |
