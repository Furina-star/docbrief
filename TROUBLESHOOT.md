# Troubleshooting

| What you see | Cause | Fix |
|:---|:---|:---|
| `Docbrief is not configured yet.` | No API key. | Set `GEMINI_API_KEY` in `.env`, or in the app's secrets on Streamlit Cloud. |
| `Service configuration error.` | The API key was rejected. | Create a new key in [Google AI Studio](https://aistudio.google.com/apikey). |
| `Too many requests right now.` | Both models hit their quota. | Wait, then press **Try again**. |
| `Service is temporarily busy.` | Gemini returned `503 UNAVAILABLE` for both models. | Press **Try again** after a few seconds. |
| `Only public web addresses can be fetched.` | The link points at a local or private address. | Use a public link, or download the file and upload it. |
| `Document appears empty or scanned` | The file has no text. Only scanned PDFs can be read from images. | Save the scan as a PDF and upload that. |
| A change to `styles.py` or another module does not show | Streamlit keeps imported modules loaded. | Stop `streamlit run app.py` and start it again. |

Server errors are logged to the terminal running Streamlit, or to **Manage app** on Streamlit Cloud.
