import streamlit as st
import plotly.io as pio
from graph import agent  # import your agent class

# -------------------------
# Streamlit UI

# -------------------------
st.set_page_config(page_title="AI Data Agent",page_icon="🤖", layout="wide")
st.title("🤖 DataAgent - Natural Language to SQL")
st.markdown("Transform your natural language questions into SQL queries and get instant insights from your database.")

# -------------------------
# Sidebar: Instructions & Example Questions
# -------------------------
with st.sidebar:
    st.header("ℹ️ How to Use")
    st.markdown("""
        **Ask natural language questions about your data:**
        createdby❤️Lakhan
        
        🔍 **Explore Database:**
        - "What tables do you have?"
        - "Show me the database schema?"
        - "Show me the structure of the sales table?"
        - "Give me sample data from CCI Profitability?"
        
        📊 **Analyze Data:**
        - "What are total sales by market?"
        - "Who are the top performing client group?"
        - "Show ODE revenue, CCI by month?"
        - "Show won CCI and Delived CCI by RDE?"
        - "Show sales, revenue and CCI by Servies?"
        
        📈 **Create Visualizations:**
        - "Plot sales by month?"
        - "Create a pie chart of Revenue by market?"
        - "Show Services distribution by market?"
        
        💡 **Pro Tips:**
        - Be specific in your questions
        - Ask for visualizations when you want charts
        - Use the examples above to get started
        """)
    

# -------------------------
# Chat input
# -------------------------
config = {"configurable": {"thread_id": "session-1"}}

user_input = st.chat_input("Ask me about your database...")

if user_input:
    # Display the user input on screen
    st.markdown(f"**You asked:** {user_input}")

    with st.spinner("Thinking..."):
        result = agent.invoke(user_input, config=config)

        # Normalize: ensure dict
        if not isinstance(result, dict):
            result = {"query_result": str(result), "final_result": str(result)}

        # Show SQL query result (markdown table or error)
        if result.get('query_result'):
            st.subheader("🔍 Query Result and 📝 AI Explanation")
            st.markdown(result["query_result"])

        # Show human-readable final answer
        #if result.get('final_result'):
         #   st.subheader("📝 AI Explanation")
          #  st.write(result["final_result"])

        # Show visualization if available
        if result.get("chart_json"):
            try:
                fig = pio.from_json(result['chart_json'])
                st.subheader("📈 Visualization")
                st.plotly_chart(fig, use_container_width=True)
            except Exception as e:
                st.error(f"Error rendering chart: {e}")
