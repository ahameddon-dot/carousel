# Run Carousel Online Without Your PC

Use this Docker version on Render, a VPS, or any cloud host that supports Docker.

This keeps the same output quality as the local app because it uses the same Python generator and Playwright browser rendering.

## Recommended: Render Docker Web Service

Render supports Docker-based web services and services must bind to `0.0.0.0` on the configured port. This project does that in `cloud_app.py`.

1. Create a GitHub repository for this project.
2. Upload/push all project files to GitHub.
3. In Render, click `New` > `Web Service`.
4. Connect the GitHub repo.
5. Choose:
   - Runtime/Language: `Docker`
   - Dockerfile path: `Dockerfile`
6. Add environment variable:
   - `CAROUSEL_PASSWORD`
   - set it to your private team password
7. Deploy.
8. Render gives you a URL like:

```text
https://your-app-name.onrender.com
```

Your data entry team can use that URL.

## Custom Domain

After Render works, add:

```text
card.intuitionintelligence.com
```

as a custom domain in Render, then update DNS where your domain is managed.

## Why Docker

The app needs Playwright/Chromium. The Docker image:

```text
mcr.microsoft.com/playwright/python:v1.60.0-noble
```

already includes the browser system dependencies. The Python packages are still installed from `requirements.txt`.

## Files Added

- `cloud_app.py`
- `Dockerfile`
- `.dockerignore`
- `RENDER_DEPLOYMENT.md`

