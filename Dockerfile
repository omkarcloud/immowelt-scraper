FROM chetan1111/botasaurus:chrome-151

ENV PYTHONUNBUFFERED=1
# Never open debug prompts/devtools on crash.
ENV ENV=production

COPY requirements.txt .

RUN python -m pip install -r requirements.txt

RUN mkdir app
WORKDIR /app
COPY . /app

EXPOSE 8000

# The image ships real Google Chrome + Xvfb. Chrome opens one immowelt search
# page to clear DataDome's check and earn its cookie (about 10 seconds, once
# every 45 minutes); every request after that is plain HTTP with that cookie.
CMD ["python", "run.py"]
