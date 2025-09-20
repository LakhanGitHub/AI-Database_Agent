"""
Tools for the agent to use.
"""
from langchain_core.tools import tool
from sqlalchemy import create_engine, text, Engine
from sqlalchemy.orm import sessionmaker, relationship, declarative_base
from langchain_community.utilities import SQLDatabase
from sqlalchemy import inspect
import pandas as pd
from langgraph.types import Command
from langchain_core.tools.base import InjectedToolCallId
from typing import Annotated
from langchain_core.messages import ToolMessage
from langchain_groq import ChatGroq
import os

#llm = ChatGroq(model="qwen/qwen3-32b")

engine = create_engine("sqlite:///mldatabase.db")

#-----------utilities-------------------
def style_plotly_figure(fig, title: str = None, xaxis: str = None, yaxis: str = None):
    """
    Apply consistent styling to a Plotly figure.
    """
    fig.update_layout(
        title=title or fig.layout.title.text or "Visualization",
        xaxis_title=xaxis or fig.layout.xaxis.title.text or "X-Axis",
        yaxis_title=yaxis or fig.layout.yaxis.title.text or "Y-Axis",
        legend=dict(
            title="Metrics",
            orientation="h",
            yanchor="bottom", y=1.02,
            xanchor="center", x=0.5,
            bgcolor="rgba(0,0,0,0)"
        ),
        width=700,
        height=400,
        plot_bgcolor="white"
    )
    return fig



@tool
def generate_visualization(
    name: str, 
    sql_query: str, 
    plotly_code: str,
    tool_call_id: Annotated[str, InjectedToolCallId]
    ) -> str:
    """Generate a visualization using Python, SQL, and Plotly. If the visualizaton is successfully generated, it's automatically rendered for the user on the frontend.
    -if question beeing asked with keyboard like: graph, chart, line chart,line graph, bar chat,bar graph pie chart, 'plot the trend', line with bar chart, bar with line chart etc

    Args:
        name: The name of the visualization. Should be a short name with underscores and no spaces.
        sql_query: The SQL query to retrieve data for the visualization. Must be a valid postgres SQL string that can be executed directly. The query will be executed and the result will be loaded into a DataFrame named 'df'.
        plotly_code: Python code that generates a Plotly figure. The code should create a variable named 'fig' that contains the Plotly figure object.

    ## Example:
    fig = go.Figure()
    fig.add_trace(go.Bar(x=df["DateKey"], y=df["Revenue"], name="Revenue", marker_color="steelblue"))
    fig.add_trace(go.Scatter(x=df["DateKey"], y=df["CCI %"], name="CCI %", mode="lines+markers", line=dict(color="firebrick", width=3)))

    fig.update_layout(
        title="Revenue vs CCI % by Month",
        xaxis_title="Month" or "Dimantion Name",
        yaxis_title="Value" or Metrics Name,
    )
        
    Returns:
      - JSON with the chart

   ## Example:
    User asks "Show me the sales, revenue, CCI and 'CCI %' trend "

    sql_query = "SELECT
                  d.DateKey,             
                  COALESCE(SUM(p.Sales),0) as Sales,
                  COALESCE(SUM(p.Revenue),0) as Revenue,
                  COALESCE(SUM(p.CCI),0) as CCI,
                  COALESCE((SUM(p.CCI)*1.0/ nullif(SUM(p.Revenue),0)),0) * 100 AS [CCI %]
                  from Market_mapping as m
                  JOIN CCI_Profitability as p
                    ON m.NewKey=p.NewKey
                  JOIN SG_Mapping as s
                    ON s.ServiceSG=p.ServiceSG
                  JOIN DimDate as d
                    ON d.MonthKey=p.Monthkey
                  where s.[Global_Flag]=0
                  GROUP BY d.DateKey"

    ## Assumptions
    Assume the data is already loaded into a DataFrame named 'df' and the following libraries are already imported for immediate use: 
    
    import pandas as pd
    import plotly.express as px
    import plotly.graph_objects as go
    import plotly
    -------------------
    ## Style & Behavior Guidelines for Plotly Code:
    - Always create a figure variable named `fig`.
    - Every chart must include:
        * A descriptive **title** (`fig.update_layout(title=...)`)
        * **X-axis label** and **Y-axis label**
        * Clean background (`plot_bgcolor="white"`)
    - Use consistent charting conventions:
        * **Revenue** → bar chart ON **X Axis** (for two matrics comparision:  if one is in number values and seocnd in percent values)
        * **Delivered CCI %** (or CCI%) → line chart with markers ON **Secondary Y Axis**
        * If both appear together, combine them (bar + line):  → bar chart should be ON **X Axis** and line chart with markers should be ON **Secondary Y Axis**
    - Prefer `go.Figure` with `add_trace()` when mixing chart types.
    """
    
    
    
    
    import io
    import os
    from contextlib import redirect_stdout, redirect_stderr

    # Create the output directory if it doesn't exist
    os.makedirs("output", exist_ok=True)

    # Set the output file path
    file_path = f"output/{name}.json"

    # Capture stdout and stderr
    stdout_capture = io.StringIO()
    stderr_capture = io.StringIO()

    # Add SQL query to the code

    pre_code = f"""
from sqlalchemy import text
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import plotly.io as pio
import plotly

# Generated SQL
with engine.connect() as conn:
    df = pd.read_sql(text(\"\"\"{sql_query}\"\"\"), conn)

# Generated plotly code
"""
    post_code = f'''
    

pio.show(fig)
# Save the figure to JSON
if 'fig' in locals() or 'fig' in globals():
    fig = style_plotly_figure(fig)
    fig_json = pio.to_json(fig)
    with open('{file_path}', 'w') as f:
        f.write(fig_json)
'''
    
    # Sandwich the plotly code like this to avoid indent errors from f-string
    
    code = pre_code + plotly_code + post_code

    # Prepare execution environment with database connection
    exec_globals = {"engine": engine}

    try:
        # Execute the code with captured output
        print(f"Executing code: \n\n{code}\n\n")
        with redirect_stdout(stdout_capture), redirect_stderr(stderr_capture):
            exec(code, exec_globals, {})

        # Get the output and error messages
        print(f"STDOUT: \n\n{stdout_capture.getvalue()}\n")
        print(f"STDERR: \n\n{stderr_capture.getvalue()}\n")

        # Check if the fig was created
        if os.path.exists(file_path):
            with open(file_path, "r") as f:
                fig_json = f.read()
            return Command(
                update={
                    # update the state keys
                    "chart_json": fig_json,
                    # update the message history
                    "messages": [
                        ToolMessage(
                            "Visualization created successfully.", 
                            tool_call_id=tool_call_id
                        )
                    ],
                }
            )
        else:
            raise Exception(f"Error: Failed to generate visualization.\n\n<stderr>\n{stderr_capture.getvalue()}\n</stderr>")

    except Exception as e:
        # Get the error message
        error_message = str(e)
        return f"Error executing visualization code: {error_message}"
    
@tool
def delivered_CCI(sql_query:str)->str:
    """calulat delived cci which is CCI/Revenue from CCI_Profitability table.
    Args:
        sql_query (str): A valid SQL query string.

    Returns:
        str: A preview of the resulting DataFrame(all rows)
        
    ## Example uses:

    sql_query =SELECT
                  d.DateKey,             
                  COALESCE(SUM(p.Sales),0) as Sales,
                  COALESCE(SUM(p.Revenue),0) as Revenue,
                  COALESCE(SUM(p.CCI),0) as CCI,
                  COALESCE((SUM(p.CCI)*1.0/ nullif(SUM(p.Revenue),0)),0) * 100 AS [CCI %]
                  from Market_mapping as m
                  JOIN CCI_Profitability as p
                    ON m.NewKey=p.NewKey
                  JOIN SG_Mapping as s
                    ON s.ServiceSG=p.ServiceSG
                  JOIN DimDate as d
                    ON d.MonthKey=p.Monthkey
                  where s.[Global_Flag]=0
                  GROUP BY d.DateKey
                  """
    # Generated SQL
    with engine.connect() as conn:
        df = pd.read_sql(text({sql_query}), conn)

    # Generated plotly code
    
    return df.to_markdown(index=False)

@tool
def get_data_info(query: str) -> str:
    """
    Retrieve database metadata in response to user questions.
    Supported queries:
    - Show schema/structure of the database
    - Count or list tables (fact/dimension if applicable)
    - Show columns and their datatypes
    - Show how many columns each table has
    - Explain relationships (foreign keys)

    Always return plain text or markdown with actual values. 
    """
    inspector = inspect(engine)
    q = query.lower()

    # List all tables
    if "how many tables" in q or "list tables" in q:
        tables = inspector.get_table_names()
        return f"The database has {len(tables)} tables:\n" + "\n".join([f"- {t}" for t in tables])

    # Show schema
    if "schema" in q or "structure" in q:
        schema_info = []
        for t in inspector.get_table_names():
            cols = inspector.get_columns(t)
            col_list = ", ".join([f"{c['name']} ({c['type']})" for c in cols])
            schema_info.append(f"{t}: {col_list}")
        return "Database Schema:\n" + "\n".join(schema_info)

    # How many columns each table has
    if "how many columns" in q or "column count" in q:
        tables = inspector.get_table_names()
        counts = []
        for t in tables:
            cols = inspector.get_columns(t)
            counts.append(f"- {t}: {len(cols)} columns")
        return "Column count by table:\n" + "\n".join(counts)

    # Show columns in a specific table
    for t in inspector.get_table_names():
        if t.lower() in q:
            cols = inspector.get_columns(t)
            return "Columns in table {}:\n{}".format(
                t, "\n".join([f"- {c['name']} ({c['type']})" for c in cols])
            )

    # Fact/Dimension heuristic
    if "fact" in q or "dimension" in q:
        tables = inspector.get_table_names()
        facts = [t for t in tables if "fact" in t.lower()]
        dims = [t for t in tables if "dim" in t.lower() or "dimension" in t.lower()]
        return f"Fact tables: {facts or 'None'}\nDimension tables: {dims or 'None'}"

    # Semantic model (relationships)
    if "semantic" in q or "design" in q or "looks like" in q:
        relationships = []
        for t in inspector.get_table_names():
            for fk in inspector.get_foreign_keys(t):
                relationships.append(f"{t}.{fk['constrained_columns']} -> {fk['referred_table']}.{fk['referred_columns']}")
        return "Relationships:\n" + ("\n".join(relationships) if relationships else "No foreign keys found.")

    # Default: full schema dump
    db = SQLDatabase(engine)
    return db.get_table_info()


    


    
    
    
    
    
                  
    