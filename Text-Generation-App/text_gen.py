import os  # Used to read environment variables
from openai import OpenAI  # OpenAI SDK client (also works with Azure-hosted OpenAI-compatible endpoints)
from dotenv import load_dotenv  # Loads variables from a .env file

# Load variables from the .env file into the environment
load_dotenv()

# Create the API client using values from the environment
client = OpenAI(
    base_url=os.getenv("endpoint"),  # The service URL to send requests to, read from the "endpoint" variable
    api_key=os.getenv("api_key"),    # The secret key used to authenticate, read from the "api_key" variable
)

# Send a chat request to the model and wait for the reply
response = client.chat.completions.create(
    model="gpt-5.4-mini",  # Which model (or deployment name) should answer
    messages=[
        # System message: sets the assistant's role, tone and rules for the whole conversation
        {"role": "system", "content": "You are an AI assistant that provides insightful and inspiring motivational quotes. Your goal is to uplift and encourage users. You should always be positive and thoughtful. Do not generate quotes that are generic or cliché."},
        # User message: the actual request the model responds to
        {"role": "user", "content": "Tell me a quote about perseverance."},
    ],
)

# The response holds a list of choices; take the first one and print the model's text reply
print(response.choices[0].message.content)
