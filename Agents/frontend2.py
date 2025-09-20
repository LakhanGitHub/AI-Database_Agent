# streamlit_app.py - Complete integration with your DataAgent

import streamlit as st
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
import plotly.io as pio
from datetime import datetime
import logging
import os
import json
import time
from typing import Dict, Any, Optional
import uuid
import sys

# Import your DataAgent
from graph import DataAgent, State, agent
from prompts import prompts

# Configure logging for Streamlit
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s | %(name)s | %(levelname)s | %(message)s',
    handlers=[logging.StreamHandler()]
)
logger = logging.getLogger("StreamlitDataAgent")

# Page configuration
st.set_page_config(
    page_title="DataAgent - NL to SQL",
    page_icon="🤖",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom CSS
st.markdown("""
<style>
    .main > div {
        padding-top: 2rem;
    }
    .stAlert > div {
        padding: 1rem;
    }
    .query-container {
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        padding: 2rem;
        border-radius: 1rem;
        margin: 1rem 0;
        color: white;
    }
    .result-container {
        background-color: #f8f9fa;
        padding: 1.5rem;
        border-radius: 0.8rem;
        border: 1px solid #e9ecef;
        margin: 1rem 0;
    }
    .sql-container {
        background-color: #2d3748;
        padding: 1rem;
        border-radius: 0.5rem;
        border-left: 4px solid #4299e1;
    }
    .metric-card {
        background: linear-gradient(45deg, #FF6B6B, #4ECDC4);
        padding: 1rem;
        border-radius: 0.5rem;
        color: white;
        text-align: center;
        margin: 0.5rem 0;
    }
</style>
""", unsafe_allow_html=True)

class StreamlitDataAgentApp:
    """Streamlit application wrapper for DataAgent"""
    
    def __init__(self):
        self.initialize_session_state()
        self.agent = self.get_agent()
        
    def initialize_session_state(self):
        """Initialize Streamlit session state"""
        defaults = {
            'chat_history': [],
            'query_count': 0,
            'agent_initialized': False,
            'current_thread_id': str(uuid.uuid4()),
            'selected_model': 'llama-3.3-70b-versatile',
            'show_sql': True,
            'auto_refresh': True
        }
        
        for key, value in defaults.items():
            if key not in st.session_state:
                st.session_state[key] = value
    
    @st.cache_resource
    def get_agent(_self):
        """Initialize and cache the DataAgent"""
        try:
            with st.spinner("Initializing DataAgent..."):
                agent = agent(
                    name="StreamlitAgent",
                    model=st.session_state.get('selected_model', 'llama-3.3-70b-versatile'),
                    system_prompt=prompts.iss_system_prompt
                )
                st.session_state.agent_initialized = True
                logger.info("DataAgent initialized successfully")
                return agent
        except Exception as e:
            st.error(f"Failed to initialize DataAgent: {e}")
            logger.error(f"Agent initialization failed: {e}")
            return None
    
    def execute_query(self, question: str) -> Dict[str, Any]:
        """Execute query through DataAgent with proper error handling"""
        if not self.agent:
            return {'error': 'DataAgent not initialized'}
            
        try:
            config = {
                'configurable': {
                    'thread_id': st.session_state.current_thread_id
                }
            }
            
            # Execute the query
            with st.spinner("Processing your question..."):
                result = self.agent.runnable.invoke({
                    "question": question,
                    "sql_query": [],
                    "query_result": "",
                    "attempts": 0,
                    "relevance": "",
                    "final_result": "",
                    "sql_error": False,
                    "chart_json": "",
                    "messages": []
                }, config=config)
            
            logger.info(f"Query executed successfully: {question[:50]}...")
            return result
            
        except Exception as e:
            error_msg = f"Query execution failed: {str(e)}"
            logger.error(error_msg)
            return {'error': error_msg}

def render_sidebar():
    """Render the sidebar with configuration options"""
    with st.sidebar:
        st.header("⚙️ Configuration")
        
        # Model selection
        model_options = [
            "llama-3.3-70b-versatile",
            "deepseek-r1-distill-llama-70b", 
            "meta-llama/llama-4-scout-17b-16e-instruct"
        ]
        
        new_model = st.selectbox(
            "Select Model:",
            model_options,
            index=model_options.index(st.session_state.selected_model)
        )
        
        if new_model != st.session_state.selected_model:
            st.session_state.selected_model = new_model
            st.cache_resource.clear()  # Clear cached agent
            st.info("Model changed. Please refresh to reinitialize.")
        
        # Database schema button
        st.header("📊 Database Info")
        if st.button("🔍 Show Schema"):
            show_database_schema()
        
        # Settings
        st.header("⚙️ Settings")
        st.session_state.show_sql = st.checkbox("Show SQL queries", value=st.session_state.show_sql)
        st.session_state.auto_refresh = st.checkbox("Auto-refresh results", value=st.session_state.auto_refresh)
        
        # Session statistics
        st.header("📈 Session Stats")
        col1, col2 = st.columns(2)
        with col1:
            st.metric("Queries", st.session_state.query_count)
        with col2:
            success_rate = calculate_success_rate()
            st.metric("Success Rate", f"{success_rate}%")
        
        # Clear session
        if st.button("🗑️ Clear Session", type="secondary"):
            clear_session()

def show_database_schema():
    """Display database schema information"""
    with st.expander("Database Schema", expanded=True):
        try:
            # You can integrate with your agent's get_database_schema() method
            schema_info = """
            **Available Tables:**
            
            📊 **sales_data**
            - id, product_id, customer_id, quantity, revenue, order_date
            
            👥 **customers** 
            - customer_id, name, email, region, signup_date
            
            🛍️ **products**
            - product_id, name, category, price, supplier
            
            📦 **orders**
            - order_id, customer_id, order_date, status, total_amount
            """
            st.markdown(schema_info)
        except Exception as e:
            st.error(f"Could not load schema: {e}")

def calculate_success_rate():
    """Calculate query success rate from history"""
    if not st.session_state.chat_history:
        return 100
    
    successful = sum(1 for item in st.session_state.chat_history if 'error' not in item['result'])
    return round((successful / len(st.session_state.chat_history)) * 100)

def clear_session():
    """Clear session data"""
    st.session_state.chat_history = []
    st.session_state.query_count = 0
    st.session_state.current_thread_id = str(uuid.uuid4())
    st.success("Session cleared successfully!")
    st.rerun()

def render_query_examples():
    """Render quick example buttons"""
    st.subheader("💡 Quick Examples")
    
    examples = [
        ("📋 Show Tables", "Show me all tables in the database"),
        ("💰 Sales Analysis", "What are the total sales by region?"),
        ("📊 Top Customers", "Who are the top 10 customers by revenue?"),
        ("📈 Revenue Trends", "Show monthly revenue trends for the last year"),
        ("🎨 Create Chart", "Create a visualization of sales by product category"),
        ("🔍 Data Exploration", "Give me the first 5 rows from each table")
    ]
    
    cols = st.columns(3)
    for i, (label, query) in enumerate(examples):
        with cols[i % 3]:
            if st.button(label, key=f"example_{i}"):
                st.session_state.current_query = query

def render_query_input():
    """Render the main query input section"""
    st.header("💬 Ask Your Data Questions")
    
    # Query input
    query_input = st.text_area(
        "Enter your question in natural language:",
        value=st.session_state.get('current_query', ''),
        height=120,
        placeholder="e.g., 'Show me sales trends by month' or 'Create a pie chart of customer segments'",
        help="Ask questions about your data in plain English. The system will convert them to SQL and provide insights."
    )
    
    # Action buttons
    col1, col2, col3 = st.columns([2, 1, 1])
    
    with col1:
        execute_button = st.button("🚀 Execute Query", type="primary")
    
    with col2:
        if st.button("🧹 Clear"):
            st.session_state.current_query = ""
            st.rerun()
    
    with col3:
        if st.button("🔄 New Thread"):
            st.session_state.current_thread_id = str(uuid.uuid4())
            st.success("New conversation started!")
    
    return query_input, execute_button

def render_results():
    """Render query results from chat history"""
    if not st.session_state.chat_history:
        st.info("No queries yet. Ask a question to get started!")
        return
    
    st.header("📋 Query Results")
    
    # Show results in reverse chronological order
    for i, chat_item in enumerate(reversed(st.session_state.chat_history)):
        query_num = len(st.session_state.chat_history) - i
        
        with st.expander(f"Query {query_num}: {chat_item['question'][:60]}...", expanded=(i == 0)):
            render_single_result(chat_item)

def render_single_result(chat_item: Dict[str, Any]):
    """Render a single query result"""
    
    # Header with timestamp
    col1, col2 = st.columns([3, 1])
    with col1:
        st.markdown(f"**Question:** {chat_item['question']}")
    with col2:
        st.caption(f"⏰ {chat_item['timestamp']}")
    
    result = chat_item['result']
    
    # Handle errors
    if 'error' in result:
        st.error(f"❌ {result['error']}")
        return
    
    # Show SQL query if enabled
    if st.session_state.show_sql and 'sql_query' in result:
        st.markdown("**Generated SQL:**")
        sql_queries = result['sql_query']
        if isinstance(sql_queries, list):
            for i, query in enumerate(sql_queries):
                st.code(query, language='sql')
        else:
            st.code(sql_queries, language='sql')
    
    # Show query results
    if 'query_result' in result and result['query_result']:
        st.markdown("**Query Results:**")
        
        # Try to render as DataFrame if it looks like tabular data
        query_result = result['query_result']
        if '|' in query_result and '---' in query_result:
            # It's markdown table format
            st.markdown(query_result)
        else:
            st.text(query_result)
    
    # Show analysis/final result
    if 'final_result' in result and result['final_result']:
        st.markdown("**Analysis:**")
        st.info(result['final_result'])
    
    # Show visualization if available
    if 'chart_json' in result and result['chart_json']:
        try:
            fig = pio.from_json(result['chart_json'])
            st.plotly_chart(fig, use_container_width=True)
        except Exception as e:
            st.warning(f"Could not display chart: {e}")

def execute_query_workflow(app: StreamlitDataAgentApp, question: str):
    """Execute the complete query workflow"""
    
    if not question.strip():
        st.warning("Please enter a question first.")
        return
    
    # Execute query
    result = app.execute_query(question)
    
    # Create chat history entry
    chat_item = {
        'question': question,
        'result': result,
        'timestamp': datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }
    
    # Add to history
    st.session_state.chat_history.append(chat_item)
    st.session_state.query_count += 1
    
    # Clear current query
    if 'current_query' in st.session_state:
        st.session_state.current_query = ""
    
    # Show status
    if 'error' not in result:
        st.success("✅ Query executed successfully!")
        logger.info(f"Query successful: {question[:50]}...")
    else:
        st.error("❌ Query failed!")
        logger.error(f"Query failed: {result.get('error', 'Unknown error')}")
    
    # Auto-refresh if enabled
    if st.session_state.auto_refresh:
        st.rerun()

def main():
    """Main application function"""
    
    # Initialize app
    app = StreamlitDataAgentApp()
    
    # Header
    st.title("🤖 DataAgent - Natural Language to SQL")
    st.markdown("Transform your natural language questions into SQL queries and get instant insights from your database.")
    
    # Show agent status
    if st.session_state.agent_initialized:
        st.success("✅ DataAgent is ready!")
    else:
        st.warning("⚠️ DataAgent initialization in progress...")
    
    # Render sidebar
    render_sidebar()
    
    # Main content
    col1, col2 = st.columns([2, 1])
    
    with col1:
        # Query examples
        render_query_examples()
        
        # Query input
        query_input, execute_button = render_query_input()
        
        # Execute if button clicked
        if execute_button:
            execute_query_workflow(app, query_input)
    
    with col2:
        st.header("ℹ️ How to Use")
        st.markdown("""
        **Ask natural language questions about your data:**
        
        🔍 **Explore Database:**
        - "What tables do you have?"
        - "Show me the structure of the sales table"
        - "Give me sample data from customers"
        
        📊 **Analyze Data:**
        - "What are total sales by region?"
        - "Who are the top performing customers?"
        - "Show revenue trends over time"
        
        📈 **Create Visualizations:**
        - "Plot sales by month"
        - "Create a pie chart of product categories"
        - "Show customer distribution by region"
        
        💡 **Pro Tips:**
        - Be specific in your questions
        - Ask for visualizations when you want charts
        - Use the examples above to get started
        """)
    
    # Results section
    st.divider()
    render_results()
    
    # Export functionality
    if st.session_state.chat_history:
        st.subheader("📥 Export Results")
        col1, col2 = st.columns(2)
        
        with col1:
            if st.button("📄 Export as JSON"):
                export_data = {
                    'session_id': st.session_state.current_thread_id,
                    'export_time': datetime.now().isoformat(),
                    'query_count': st.session_state.query_count,
                    'chat_history': st.session_state.chat_history
                }
                
                st.download_button(
                    label="Download JSON",
                    data=json.dumps(export_data, indent=2),
                    file_name=f"dataagent_session_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json",
                    mime="application/json"
                )
        
        with col2:
            if st.button("📊 Generate Report"):
                st.info("Report generation feature coming soon!")

if __name__ == "__main__":
    main()