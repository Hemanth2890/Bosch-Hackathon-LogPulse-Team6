FROM python:3.11-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
# fetch the loghub 2k samples if they were not copied in
RUN test -d data/raw/loghub || git clone --depth 1 https://github.com/logpai/loghub.git data/raw/loghub
# run the Day 1 LangGraph pipeline at build time so the dashboard starts with results
RUN python run_day1.py
EXPOSE 8501
CMD ["streamlit", "run", "app.py", "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true"]
