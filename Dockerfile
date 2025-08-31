FROM public.ecr.aws/lambda/python:3.12

# Keep builds reproducible & quiet
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_PROGRESS_BAR=off \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /var/task

# 1) Install deps (leverage layer cache)
COPY requirements.txt /var/task/
RUN python -m pip install --no-cache-dir -r requirements.txt

# 2) Copy code last (changes won’t invalidate dependency layer)
COPY . /var/task/

# Lambda entrypoint (module.function)
CMD ["app.lambda_handler"]
