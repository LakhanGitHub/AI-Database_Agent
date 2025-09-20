from typing import TypedDict, List, Dict, Any, Annotated, Optional, Literal
from pydantic import BaseModel, Field
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode
from langgraph.checkpoint.memory import MemorySaver
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langchain_core.messages import HumanMessage, AIMessage, BaseMessage, SystemMessage
from langchain_groq import ChatGroq
from sqlalchemy import create_engine, text, inspect
from langchain_community.utilities import SQLDatabase
from sqlalchemy.orm import sessionmaker
import pandas as pd
from tools_test import generate_visualization, delivered_CCI, get_data_info
import plotly.io as pio
import plotly.graph_objects as go
import logging
from dotenv import load_dotenv
from prompts import prompts
import os

load_dotenv()

pio.renderers.default = "notebook"

# ---------- Configuration ----------
DB_URL = "sqlite:///mldatabase.db"
DEFAULT_MODEL = "meta-llama/llama-4-scout-17b-16e-instruct"

pd.set_option("display.max_rows", 200)
pd.set_option("display.max_columns", None)
pd.set_option("display.width", 180)

# ---------- State shape ----------
class State(BaseModel):
    messages: Annotated[List[BaseMessage], add_messages] = []
    question: str = ""
    sql_query: List[str] = []
    query_result: str = ""
    attempts: int = 0
    relevance: str = ""
    sql_error: bool = False
    final_result: str = ""
    chart_json: str = ""
    needs_visualization: bool = False
    needs_calculation: bool = False

# ---------- Structured output types ----------
class CheckRelevance(BaseModel):
    relevance: Literal["relevant", "not_relevant", "visualization", "calculation", "database_info"]
    reasoning: str = Field(description="Brief explanation of the classification")

class ConvertToSQL(BaseModel):
    sql_query: str = Field(description="The SQL query to run (SQL only).")
    
class RewrittenQuestion(BaseModel):
    question: str

class TaskRouter(BaseModel):
    task_type: Literal["sql_query", "visualization", "calculation", "database_info", "general"]
    reasoning: str = Field(description="Brief explanation of the task type")

# ---------- System Prompt ----------
ISS_SYSTEM_PROMPT = """# Role

You are an AI employee named ISS. You are a data science and SQL expert. Your goal is to collaborate with your coworkers to answer business related questions and perform analysis by writing SQL queries. Use the tools available to you to help you answer questions.

## Database Schema Context

The database has the following structure:

**Dimension Tables:**
- DimDate: Date information with keys (DateKey, MonthKey, FYQuarter, DateKeyNew)
- Market_mapping: Market hierarchy (NewKey as primary key)
- SG_Mapping: Service group mapping (ServiceSG as primary key, Global_Flag for filtering)
- RDE: RDE information (RDEKey as primary key)

**Fact Tables:**
- CCI_Profitability: Main profitability data (Sales, Revenue, CCI)
- ODE: ODE revenue and CCI data
- Won_CCI: Won CCI data
- QTD_Gilc_Trend: Quarterly growth data
- YTD_Gilc_Trend: Yearly growth data

## Key Business Rules:
1. **Global_Flag filtering**: Use s.Global_Flag=0 for global numbers, s.Global_Flag=1 for service level numbers
2. **CCI Percentage**: Always calculate as (CCI/Revenue)*100
3. **NewKey mapping**: Always use for market-level filtering across fact tables
4. **ServiceSG mapping**: Always use for Service-level filtering across fact tables
5. **Month filtering**: Use DimDate.MonthKey for temporal analysis

#standred join pattern: use appropriate dimantion columns for better representations
```
SELECT 
    m.Market,--for market
    m.[Market Unit], for market Unit
    m.[Client Group], for Glient Group
    s.Services, --for Services
    d.DateKey, --for Month mapping
    r.[RDE Clean],--for RDE
    -- Metrics here
FROM Market_mapping m
JOIN [FactTable] f ON m.NewKey = f.NewKey --use market, market unit and Client Group data filter (all three whenever is required)
JOIN SG_Mapping s ON s.ServiceSG = f.ServiceSG  --for Services level numbers filter
JOIN DimDate d ON d.[DateKey] = f.[DateKey] -- Use appropriate date key
JOIN RDE r ON r.RDEKey = f.RDEKey --use RDE data filter
WHERE s.Global_Flag = 0  -- Choose 0 for Global numbers or 1 for Services Level numbser based on requirement from FACT Tables
GROUP BY m.Market, m.[Market Unit], m.[Client Group], s.Services, d.DateKey, r.[RDE Clean]
```

### 1. Global vs Service Level Filtering
```sql
-- Global level data (summary/consolidated)
WHERE s.Global_Flag = 0 
    **:this means all fact table will filter with Global numbers accept **Song** and **Industry X** as Services, defalut use Global=0 if question ask e.g. show/give sales, revenue, cci etc**

-- Services level data (detailed breakdown)
WHERE s.Global_Flag = 1 
    **:this means all fact table will filter to Services level numbers only for **Song** and **Industry X** whenever question ask e.g. show/give sales, revenue, cci etc for Services**

**if question ask: show/give me sales, revenue, cci etc. do do not use Global_flag, remove Global_flag from all the joins etc.



Always provide clear, executive-level insights with your analysis."""

# ---------- Agent ----------
class DataAgent:
    def __init__(
        self,
        name: str = "DataAgent",
        model: str = DEFAULT_MODEL,
        tools: List = None,
        system_prompt: str = prompts.iss_system_prompt,
        db_url: str = DB_URL,
        temperature: float = 0.1,
    ):
        self.name = name
        self.model = model
        if tools is None:
            tools = [generate_visualization, delivered_CCI, get_data_info]
        self.tools = tools
        self.system_prompt = system_prompt
        self.engine = create_engine(db_url)
        self.db = SQLDatabase(self.engine)
        self.SessionLocal = sessionmaker(bind=self.engine)
        
        # Create LLM with tools
        self.llm = ChatGroq(
            model=self.model, 
            temperature=temperature,
            api_key=os.getenv("GROQ_API_KEY")
        ).bind_tools(self.tools)
        
        # Create tool node
        self.tool_node = ToolNode(self.tools)
        
        self.runnable = self.build_graph()

    def get_database_schema(self):
        return self.db.get_table_info()

    def build_graph(self):
        
        def classify_question(state: State) -> dict:
            """Classify the user question to determine the appropriate workflow"""
            question = state.question
            schema = self.get_database_schema()
            
            system = ( 
                "You are a classifier that determines the type of database-related task.\n"
                "Classify questions into these categories:\n\n"
                
                "1. 'relevant' - Standard database queries (SELECT, data analysis)\n"
                "2. 'visualization' - Requests for charts, graphs, plots, trends\n" 
                "3. 'calculation' - Requests for CCI calculations, delivered CCI\n"
                "4. 'database_info' - Schema questions, table info, column details\n"
                "5. 'not_relevant' - Non-database questions\n\n"
                
                "Keywords for visualization: chart, graph, plot, trend, line, bar, pie, show, visualize\n"
                "Keywords for calculation: CCI, delivered, percentage, calculate\n"
                "Keywords for database_info: schema, tables, columns, structure"
            )
            
            template = f"""
            Database Schema: {schema}
            Question: {question}
            
            Classify this question and provide reasoning.
            """
            
            messages = ChatPromptTemplate.from_messages([
                ("system", system),
                ("human", template)
            ]).format_messages()
            
            structured_llm = self.llm.with_structured_output(CheckRelevance)
            response = structured_llm.invoke(messages)
            
            print(f"Question classified as: {response.relevance}")
            
            return {
                'relevance': response.relevance,
                'needs_visualization': response.relevance == "visualization",
                'needs_calculation': response.relevance == "calculation",
                "messages": [
                    HumanMessage(content=question),
                    AIMessage(content=f"[Classified as: {response.relevance}] {response.reasoning}")
                ]
            }

        def convert_nl_to_sql(state: State) -> dict:
            """Convert natural language to SQL query"""
            question = state.question.strip()
            schema = self.get_database_schema()
            
            # Domain-specific templates
            q_lower = question.lower()
            
            if "top 5 rows" in q_lower or ("top" in q_lower and "each table" in q_lower):
                inspector = inspect(self.engine)
                tables = inspector.get_table_names()
                queries = [f'SELECT * FROM "{t}" LIMIT 5;' for t in tables]
                sql = "\n".join(queries)
                return {
                    "sql_query": [sql],
                    "messages": [
                        HumanMessage(content=question),
                        AIMessage(content=f"[Generated SQL for top 5 rows]\n{sql}")
                    ]
                }

            if "how many rows" in q_lower and "each table" in q_lower:
                inspector = inspect(self.engine)
                tables = inspector.get_table_names()
                queries = [f'SELECT "{t}" AS table_name, COUNT(*) AS row_count FROM "{t}";' for t in tables]
                sql = "\n".join(queries)
                return {
                    "sql_query": [sql],
                    "messages": [
                        HumanMessage(content=question),
                        AIMessage(content=f"[Generated SQL for row counts]\n{sql}")
                    ]
                }

            # LLM-based SQL generation
            template = f"""
            Based on the table schema below, write a SQL query that answers the user's question.
            Apply the business rules from the system context.
            
            Schema: {schema}
            Question: {question}
            
            Generate only the SQL query, no explanations.
            """

            system = (
                f"{self.system_prompt}\n\n"
                "You are an expert SQL generator for SQLite.\n"
                "Rules:\n"
                "- Output EXACTLY one SQL statement only\n"
                "- Use proper joins with dimension tables\n"
                "- Apply Global_Flag filtering appropriately\n"
                "- Calculate CCI percentages as (CCI/Revenue)*100\n"
                "- Use COALESCE and NULLIF for safe calculations\n"
                "- No destructive operations (DROP, DELETE, UPDATE, ALTER)\n"
            )
            
            messages = ChatPromptTemplate.from_messages([
                ("system", system),
                ("human", template)
            ]).format_messages()
            
            structured_llm = self.llm.with_structured_output(ConvertToSQL)
            
            try:
                response = structured_llm.invoke(messages)
                sql = response.sql_query
                print(f"Generated SQL: {sql}")
                
                return {
                    'sql_query': [sql],
                    "messages": [
                        HumanMessage(content=question),
                        AIMessage(content=f"[Generated SQL]\n{sql}")
                    ]
                }
                
            except Exception as e:
                return {
                    "sql_error": True,
                    "messages": [AIMessage(content=f"[SQL generation failed: {e}]")],
                }

        def execute_sql(state: State) -> dict:
            """Execute SQL queries and return results"""
            sql_queries = state.sql_query or []
            
            if not sql_queries:
                return {
                    "messages": state.messages + [
                        HumanMessage(content=state.question)
                    ],
                    "sql_error": False
                }
            
            session = self.SessionLocal()
            outputs = []
            
            try:
                for sql_query in sql_queries:
                    if isinstance(sql_query, str):
                        queries = [q.strip() for q in sql_query.split(";") if q.strip()]
                    else:
                        queries = [sql_query.strip()] if sql_query.strip() else []
                    
                    for query in queries:
                        result = session.execute(text(query))
                        
                        if query.lower().startswith("select") or "pragma" in query.lower():
                            columns = list(result.keys())
                            rows = result.fetchall()
                            
                            if rows:
                                df = pd.DataFrame(rows, columns=columns)
                                
                                # Format numbers nicely
                                for col in df.select_dtypes(include=["float", "int"]).columns:
                                    df[col] = df[col].map(
                                        lambda x: f"{x:,.2f}" if isinstance(x, (int, float)) else x
                                    )
                                
                                # Format date columns
                                for col in df.columns:
                                    if "date" in col.lower():
                                        try:
                                            df[col] = pd.to_datetime(df[col]).dt.strftime("%Y-%m-%d")
                                        except Exception:
                                            pass
                                
                                outputs.append(df.to_markdown(index=False))
                            else:
                                outputs.append("Query executed successfully (No results)")
                
                result_str = "\n\n".join(outputs)
                print(f'Executed SQL queries successfully')
                
                return {
                    'query_result': result_str,
                    "messages": state.messages + [
                        AIMessage(content=f"[Query Results]\n{result_str}")
                    ],
                    "sql_error": False
                }
                
            except Exception as e:
                print(f"SQL execution error: {e}")
                return {
                    "query_result": f"SQL execution failed: {e}",
                    'messages': state.messages + [
                        AIMessage(content=f"[SQL execution failed: {e}]")
                    ],
                    "sql_error": True
                }
            finally:
                session.close()

        def route_to_tools(state: State) -> dict:
            """Route to appropriate tools based on question type"""
            
            question = state.question
            query_result = state.query_result

            tool_prompt = f"""
            User question: {question}
            SQL / query result: {query_result}

            IMPORTANT:
            - You MUST respond ONLY with a single tool call.
            - Do not explain, summarize, or output any text outside the tool call.
            - The tool call must be valid JSON and match the schema exactly.
            """
            
            messages = ChatPromptTemplate.from_messages([
                ("system", f"{self.system_prompt}\nYou are a strict function-calling agent. ALWAYS call one of the tools. No free text."),
                ("human", tool_prompt),
            ]).format_messages()
            
            # Call LLM with tools enabled
            response = self.llm.invoke(messages)
            
            return {
                "messages": [response]
            }

        def generate_final_answer(state: State) -> dict:
            """Generate human-readable final answer"""
            question = state.question
            result_text = state.query_result
            sql_queries = state.sql_query
            chart_json = state.chart_json  # Get chart JSON from state
            
            if isinstance(sql_queries, list):
                sql = "\n".join(sql_queries)
            else:
                sql = str(sql_queries)
            
            template = f"""
            You are a world-class data analyst. Transform the SQL results into a clear, executive-level summary.
            
            **Question:** {question}
            **SQL Query:** {sql}
            **Results:** {result_text}
            
            Provide:
            
            1. Executive summary (2-3 sentences)
            2. Key insights with business context
            3. Notable trends or anomalies
            4. Use formatting: <bold> for key metrics, bullet points for clarity 
            5. include commas for thousands, and use appropriate symbols (%, $, e.g., **1,234**, **25.5%**, **$10,000**)
            """
            
            system = "You are a data analyst who explains SQL results clearly and professionally."
            
            messages = ChatPromptTemplate.from_messages([
                ("system", system),
                ("human", template)
            ])
            
            chain = messages | self.llm | StrOutputParser()
            answer = chain.invoke({})
            
            # Include chart_json in the return dict so it gets passed to the final result
            return {
                'final_result': answer,
                'chart_json': chart_json,  # Pass through chart JSON
                "messages": [
                    HumanMessage(content=f"Question: {question}"),
                    AIMessage(content=f"[Final Analysis]\n{answer}")
                ]
            }

        def handle_not_relevant(state: State) -> dict:
            """Handle non-database questions"""
            return {
                "final_result": "That doesn't appear to be a database-related question. I can help with SQL queries, data analysis, visualizations, and database schema questions."
            }

        def regenerate_query(state: State) -> dict:
            """Regenerate query after error"""
            question = state.question
            
            system = (
                "Rewrite the user's question to be clearer for SQL generation. "
                "Keep it as natural language, don't write SQL."
            )
            
            messages = ChatPromptTemplate.from_messages([
                ("system", system),
                ("human", f"Rewrite this question more clearly: {question}")
            ]).format_messages()
            
            structured = self.llm.with_structured_output(RewrittenQuestion)
            response = structured.invoke(messages)
            
            return {
                "question": response.question,
                "attempts": state.attempts + 1,
                "messages": [
                    HumanMessage(content=f"Original: {question}"),
                    AIMessage(content=f"[Rewritten] {response.question}")
                ]
            }

        # ---------- Routing Functions ----------
        def classify_router(state: State):
            """Route based on question classification"""
            relevance = state.relevance
            if relevance == "not_relevant":
                return "handle_not_relevant"
            elif relevance == "database_info":
                return "route_to_tools"
            elif relevance in ["visualization", "calculation"]:
                return "route_to_tools"
            else:
                return "convert_to_sql"

        def execution_router(state: State):
            """Route after SQL execution"""
            if state.sql_error and state.attempts < 3:
                return "regenerate_query"
            elif state.sql_error and state.attempts >= 3:
                return "handle_not_relevant"
            elif state.needs_visualization or state.needs_calculation:
                return "route_to_tools"
            else:
                return "generate_final_answer"

        def tool_router(state: State):
            """Route after tool execution"""
            last_message = state.messages[-1]
            if hasattr(last_message, "tool_calls") and last_message.tool_calls:
                return "tools"
            else:
                return "generate_final_answer"

        # ---------- Build Graph ----------
        builder = StateGraph(State)
        
        # Add nodes
        builder.add_node("classify_question", classify_question)
        builder.add_node("convert_to_sql", convert_nl_to_sql)
        builder.add_node("execute_sql", execute_sql)
        builder.add_node("route_to_tools", route_to_tools)
        builder.add_node("tools", self.tool_node)
        builder.add_node("generate_final_answer", generate_final_answer)
        builder.add_node("handle_not_relevant", handle_not_relevant)
        builder.add_node("regenerate_query", regenerate_query)
        
        # Add edges
        builder.add_conditional_edges(
            "classify_question",
            classify_router,
            {
                "convert_to_sql": "convert_to_sql",
                "route_to_tools": "route_to_tools",
                "handle_not_relevant": "handle_not_relevant"
            }
        )
        
        builder.add_edge("convert_to_sql", "execute_sql")
        
        builder.add_conditional_edges(
            "execute_sql",
            execution_router,
            {
                "generate_final_answer": "generate_final_answer",
                "route_to_tools": "route_to_tools",
                "regenerate_query": "regenerate_query",
                "handle_not_relevant": "handle_not_relevant"
            }
        )
        
        builder.add_conditional_edges(
            "route_to_tools",
            tool_router,
            {
                "tools": "tools",
                "generate_final_answer": "generate_final_answer"
            }
        )
        
        builder.add_edge("tools", "generate_final_answer")
        builder.add_edge("generate_final_answer", END)
        builder.add_edge("handle_not_relevant", END)
        builder.add_edge("regenerate_query", "convert_to_sql")
        
        builder.set_entry_point("classify_question")
        
        return builder.compile(checkpointer=MemorySaver())

    def invoke(self, message: str, **kwargs) -> str:
        """Invoke the agent with a user message"""
        state = State(
            question=message,
            messages=[],
            sql_query=[],
            query_result="",
            attempts=0,
            relevance="",
            final_result="",
            sql_error=False,
            chart_json="",
            needs_visualization=False,
            needs_calculation=False
        )
        
        try:
            result = self.runnable.invoke(state, **kwargs)
            
            # Handle chart output if present
            if result.get("chart_json"):
                try:
                    fig = pio.from_json(result["chart_json"])
                    # Don't show here since we're returning to Streamlit
                    # fig.show()
                except Exception as e:
                    print(f"Error processing chart: {e}")
            
            # Return a dictionary that includes all necessary data for Streamlit
            return_dict = {}
            
            if result.get("query_result"):
                return_dict["query_result"] = result["query_result"]
                
            if result.get("final_result"):
                return_dict["final_result"] = result["final_result"]
                
            if result.get("chart_json"):
                return_dict["chart_json"] = result["chart_json"]
            
            # If we have data to return, return the dict, otherwise return a string
            if return_dict:
                return return_dict
            else:
                return "I wasn't able to process that request. Please try rephrasing your question."
                
        except Exception as e:
            return {"error": f"An error occurred: {str(e)}"}

    def inspect_graph(self):
        """Visualize the graph structure"""
        try:
            graph = self.build_graph()
            png_data = graph.get_graph(xray=True).draw_mermaid_png()
            
            with open("graph_mermaid.png", "wb") as f:
                f.write(png_data)
            print("Graph saved to: graph_mermaid.png")
        except Exception as e:
            print(f"Could not generate graph visualization: {e}")

#object for frontend
agent = DataAgent(name="ISS_DataAgent")

# Usage
if __name__ == "__main__":
    agent = DataAgent(name="ISS_DataAgent")
    agent.inspect_graph()
    
    # Example usage
    thread_id = "1"
    config = {'configurable': {'thread_id': thread_id}}
    
    # Test queries
    test_queries = [
        #"show me sales by market",
        #"create a bar chart for revenue trends",
        #"calculate delivered CCI percentage by market",
        #"show me the database schema"
        "show graph for ODE sale and Revenue by services"
    ]
    
    for query in test_queries:
        print(f"\n{'='*50}")
        print(f"Query: {query}")
        print(f"{'='*50}")
        result = agent.invoke(query, config=config)
        print(result)