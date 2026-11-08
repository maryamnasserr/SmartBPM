import os

def main():
    print("Script started...", flush=True)

    if not os.environ.get("GROQ_API_KEY"):
        print("Missing API key. Set GROQ_API_KEY in your terminal first.")
    else:
        try:
            from groq import Groq
            client = Groq(timeout=30.0, max_retries=0)

            print("Sending request to Groq...", flush=True)

            response = client.chat.completions.create(
                model="openai/gpt-oss-20b",
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You are a business process analyst for SmartBPM. "
                            "Explain findings simply. Do not invent metrics."
                        ),
                    },
                    {
                        "role": "user",
                        "content": (
                            "An approval activity has an average waiting time "
                            "of 48 hours. Suggest two possible improvements "
                            "and explain what evidence is needed to assess them."
                        ),
                    },
                ],
                max_completion_tokens=400,
            )

            print("\nGroq response:")
            print(response.choices[0].message.content)

        except Exception as error:
            print(f"\nRequest failed ({type(error).__name__}); provider details omitted.")

if __name__ == "__main__":
    main()
