# Tavomi

Tavomi helps families in India trace a loved one’s finances after a death. Ask about an unfamiliar payment by voice or text in Tamil, Hindi, or English, then open the statement row or receipt behind the answer.

## Run the full app

Install Docker with Compose, then run this from the repository root.

```sh
docker compose up
```

Open [localhost:8765](http://localhost:8765). Tavomi starts without a `.env` file or API keys.

As a guest, choose **Explore demo**, open **Appa’s financial records**, then select **Case tour** in the left sidebar.

## Environment variables

Copy [.env.example](.env.example) to `.env` to configure optional integrations.

```dotenv
GOOGLE_WEB_CLIENT_ID=
WISPR_API_KEY=
AI_PROVIDER=
GROQ_API_KEY=
GLOO_API_KEY=
SPEECH_PROVIDER=
THEVOICE_API_KEY=
```
