FROM acrdrommeplan.azurecr.io/pg-data-sync

WORKDIR /app

COPY pyproject.toml uv.lock main.py view.py ./
COPY config.yml config/

RUN uv sync

CMD [ "uv", "run", "main.py" ]