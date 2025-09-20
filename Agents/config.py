from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_groq import ChatGroq
from dotenv import load_dotenv
load_dotenv()


def llm_groq():
    model = ChatGroq(model="mixtral-8x7b-32768")
    return model


def llm_google():
    model = ChatGoogleGenerativeAI(model="gemini-1.5-flash")
    return model

