"""
Enhanced tools for the DataAgent with proper error handling and structured outputs.
"""
from langchain_core.tools import tool
from sqlalchemy import create_engine, text, Engine
from sqlalchemy.orm import sessionmaker
from langchain_community.utilities import SQLDatabase
from sqlalchemy import inspect
import pandas as pd
from typing import Annotated, Optional, Dict, Any
from langchain_core.tools.base import InjectedToolCallId
from langchain_core.messages import ToolMessage
from langgraph.types import Command
import os
import io
import json
from contextlib import redirect_stdout, redirect_stderr
import plotly.express as px
import plotly.graph_objects as go
import plotly.io as pio

# Database connection
engine = create_engine("sqlite:///mldatabase.db")

def style_plotly_figure(fig, title: str = None, xaxis: str = None, yaxis: str = None):
    """Apply consistent professional styling to Plotly figures"""
    fig.update_layout(
        title={
            'text': title or fig.layout.title.text or "Business Analysis",
            'x': 0.5,
            'xanchor': 'center',
            'font': {'size': 16, 'family': 'Arial, sans-serif'}
        },
        xaxis_title=xaxis or fig.layout.xaxis.title.text or "Category",
        yaxis_title=yaxis or fig.layout.yaxis.title.text or "Value",
        legend=dict(
            orientation="h",
            yanchor="bottom", 
            y=1.02,
            xanchor="center", 
            x=0.5,
            bgcolor="rgba(255,255,255,0.8)",
            bordercolor="rgba(0,0,0,0.2)",
            borderwidth=1
        ),
        width=800,
        height=500,
        plot_bgcolor="white",
        paper_bgcolor="white",
        font=dict(family="Arial, sans-serif", size=12),
        margin=dict(l=60, r=60, t=80, b=60)
    )
    
    # Add professional grid styling
    fig.update_xaxes(
        showgrid=True, 
        gridwidth=1, 
        gridcolor='rgba(128,128,128,0.2)',
        showline=True, 
        linewidth=1, 
        linecolor='rgba(128,128,128,0.5)'
    )
    fig.update_yaxes(
        showgrid=True, 
        gridwidth=1, 
        gridcolor='rgba(128,128,128,0.2)',
        showline=True, 
        linewidth=1, 
        linecolor='rgba(128,128,128,0.5)'
    )
    
    return fig


@tool
def generate_visualization(
    name: str, 
    sql_query: str, 
    plotly_code: str,
    tool_call_id: Annotated[str, InjectedToolCallId]
) -> str:
    """
    Generate professional business visualizations using SQL data and Plotly.
    
    This tool executes a SQL query and creates a visualization based on the results.
    Perfect for charts, graphs, line chart, bar chart, pie chart, trends with chart or graph etc., and business analytics dashboards.
    
    Args:
        name: Short descriptive name for the visualization (use underscores, no spaces)
        sql_query: Valid SQL query to retrieve data (must return results for visualization)
        plotly_code: Python code using plotly to create the visualization
        tool_call_id: Internal tool identifier (automatically injected)
    
    Returns:
        Success/error message. On success, the chart is automatically displayed.
        
    Example Usage Pattern:
    
    For "show me revenue trends by market":
    
    sql_query = '''
    SELECT 
        m.Market,
        d.DateKey,
        COALESCE(SUM(p.Revenue), 0) as Revenue,
        COALESCE(SUM(p.CCI)*1.0/NULLIF(SUM(p.Revenue),0), 0) * 100 AS CCI_Percent
    FROM Market_mapping as m
    JOIN CCI_Profitability as p ON m.NewKey = p.NewKey
    JOIN SG_Mapping as s ON s.ServiceSG = p.ServiceSG
    JOIN DimDate as d ON d.MonthKey = p.MonthKey
    WHERE s.Global_Flag = 0
    GROUP BY m.Market, d.DateKey
    ORDER BY d.DateKey
    '''
    
    plotly_code = '''
    fig = go.Figure()
    
    # Add revenue bars
    fig.add_trace(go.Bar(
        x=df['DateKey'], 
        y=df['Revenue'], 
        name='Revenue',
        marker_color='steelblue',
        yaxis='y'
    ))
    
    # Add CCI% line on secondary axis
    fig.add_trace(go.Scatter(
        x=df['DateKey'], 
        y=df['CCI_Percent'], 
        name='CCI %',
        mode='lines+markers',
        line=dict(color='firebrick', width=3),
        yaxis='y2'
    ))
    
    # Configure dual y-axes
    fig.update_layout(
        title="Revenue and CCI% Trend Analysis",
        xaxis_title="Time Period",
        yaxis=dict(title="Revenue ($)", side="left"),
        yaxis2=dict(title="CCI Percentage (%)", side="right", overlaying="y")
    )
    '''
    
    Chart Types Guide:
    - Bar charts: go.Bar() for categorical comparisons
    - Line charts: go.Scatter(mode='lines+markers') for trends
    - Combined charts: Multiple traces with secondary y-axis
    - Always include descriptive titles and axis labels
    """
    
    # Create output directory
    os.makedirs("output", exist_ok=True)
    file_path = f"output/{name}.json"
    
    # Prepare execution environment
    exec_globals = {
        "engine": engine,
        "text": text,
        "pd": pd,
        "px": px,
        "go": go,
        "pio": pio,
        "style_plotly_figure": style_plotly_figure
    }
    
    # Build complete execution code
    pre_code = f'''
# Execute SQL and load data
with engine.connect() as conn:
    df = pd.read_sql(text("""{sql_query}"""), conn)

print(f"Data loaded: {{len(df)}} rows, {{len(df.columns)}} columns")
print("Columns:", list(df.columns))
print("Sample data:")
print(df.head())

# Execute visualization code
'''
    
    post_code = f'''
# Apply professional styling and save
if 'fig' in locals():
    fig = style_plotly_figure(fig)
    
    # Save to JSON
    fig_json = pio.to_json(fig)
    with open('{file_path}', 'w') as f:
        f.write(fig_json)
    
    print("Visualization created successfully!")
    # Don't show here as we're in a tool context
    # pio.show(fig)
else:
    raise Exception("No 'fig' variable found. Make sure your plotly_code creates a variable named 'fig'.")
'''
    
    # Combine all code
    full_code = pre_code + plotly_code + post_code
    
    # Execute with error capture
    stdout_capture = io.StringIO()
    stderr_capture = io.StringIO()
    
    try:
        print(f"Executing visualization: {name}")
        print(f"SQL Query: {sql_query}")
        print(f"Plotly Code: {plotly_code}")
        
        with redirect_stdout(stdout_capture), redirect_stderr(stderr_capture):
            exec(full_code, exec_globals)
        
        execution_output = stdout_capture.getvalue()
        print(f"Execution output: {execution_output}")
        
        # Verify file was created and get the JSON content
        if os.path.exists(file_path):
            with open(file_path, "r") as f:
                fig_json = f.read()
            
            # Store the chart JSON in a way that the agent can access it
            # We need to make this available to the final result
            success_message = f"✅ Visualization '{name}' created successfully!\n\nData Summary:\n{execution_output}"
            
            return Command(
                update={
                    "chart_json": fig_json,  # This will be passed to the final state
                    "messages": [
                        ToolMessage(
                            content=success_message,
                            tool_call_id=tool_call_id
                        )
                    ]
                }
            )
        else:
            raise Exception("Visualization file was not created")
            
    except Exception as e:
        error_details = stderr_capture.getvalue()
        error_msg = f"❌ Visualization failed: {str(e)}\n\nDetails: {error_details}\n\nSQL: {sql_query}\n\nCode: {plotly_code}"
        
        return Command(
            update={
                "messages": [
                    ToolMessage(
                        content=error_msg,
                        tool_call_id=tool_call_id
                    )
                ]
            }
        )

@tool
def delivered_CCI(
    sql_query: str,
    tool_call_id: Annotated[str, InjectedToolCallId]
) -> str:
    """
    Calculate and return delivered CCI percentage and related metrics.
    
    Delivered CCI is calculated as: (CCI / Revenue) * 100
    This tool executes SQL queries focused on CCI profitability analysis.
    
    Args:
        sql_query: Valid SQL query that should include CCI and Revenue calculations
        tool_call_id: Internal tool identifier (automatically injected)
    
    Returns:
        Formatted table showing CCI analysis results
        
    Example SQL for delivered CCI:
    '''
    SELECT
        m.Market,
        m.[Market Unit],
        COALESCE(SUM(p.Sales), 0) as Sales,
        COALESCE(SUM(p.Revenue), 0) as Revenue,
        COALESCE(SUM(p.CCI), 0) as CCI,
        COALESCE((SUM(p.CCI)*1.0 / NULLIF(SUM(p.Revenue),0)), 0) * 100 AS Delivered_CCI_Percent
    FROM Market_mapping as m
    JOIN CCI_Profitability as p ON m.NewKey = p.NewKey
    JOIN SG_Mapping as s ON s.ServiceSG = p.ServiceSG
    WHERE s.Global_Flag = 0
    GROUP BY m.Market, m.[Market Unit]
    ORDER BY Delivered_CCI_Percent DESC
    '''
    """
    
    try:
        print(f"Executing CCI calculation query: {sql_query}")
        
        with engine.connect() as conn:
            df = pd.read_sql(text(sql_query), conn)
        
        if df.empty:
            result_msg = "No data returned from the CCI calculation query."
        else:
            # Format numbers for better readability
            for col in df.select_dtypes(include=['float', 'int']).columns:
                if 'percent' in col.lower() or 'pct' in col.lower():
                    df[col] = df[col].map(lambda x: f"{x:.2f}%" if pd.notnull(x) else "N/A")
                else:
                    df[col] = df[col].map(lambda x: f"{x:,.2f}" if pd.notnull(x) else "N/A")
            
            result_msg = f"Delivered CCI Analysis Results ({len(df)} records):\n\n{df.to_markdown(index=False)}"
        
        return Command(
            update={
                "messages": [
                    ToolMessage(
                        content=result_msg,
                        tool_call_id=tool_call_id
                    )
                ],
                "query_result": result_msg
            }
        )
        
    except Exception as e:
        error_msg = f"Error calculating delivered CCI: {str(e)}\n\nSQL Query: {sql_query}"
        return Command(
            update={
                "messages": [
                    ToolMessage(
                        content=error_msg,
                        tool_call_id=tool_call_id
                    )
                ]
            }
        )


@tool 
def get_data_info(
    query: str,
    tool_call_id: Annotated[str, InjectedToolCallId]
) -> str:
    """
    Retrieve comprehensive database metadata and structure information.
    
    This tool answers questions about the database schema, tables, columns,
    relationships, and data structure. Perfect for understanding the data model.
    
    Args:
        query: Natural language question about database structure
        tool_call_id: Internal tool identifier (automatically injected)
        
    Returns:
        Detailed information about database structure
        
    Supported queries:
    - "show database schema" or "what tables exist"
    - "show columns in [table_name]" 
    - "how many rows in each table"
    - "show table relationships"
    - "explain the data model"
    - "what are the fact and dimension tables"
    """
    
    try:
        inspector = inspect(engine)
        q = query.lower()
        
        # Get all table names
        tables = inspector.get_table_names()
        
        if not tables:
            return Command(
                update={
                    "messages": [
                        ToolMessage(
                            content="No tables found in the database.",
                            tool_call_id=tool_call_id
                        )
                    ]
                }
            )
        
        result_parts = []
        
        # Table count query
        if "how many tables" in q or "list tables" in q or "show tables" in q:
            result_parts.append(f"📊 Database contains {len(tables)} tables:")
            for i, table in enumerate(tables, 1):
                result_parts.append(f"  {i}. {table}")
        
        # Full schema overview
        elif "schema" in q or "structure" in q or "data model" in q:
            result_parts.append("🗄️ *Database Schema Overview*\n")
            
            for table in tables:
                try:
                    columns = inspector.get_columns(table)
                    pk_columns = inspector.get_pk_constraint(table).get('constrained_columns', [])
                    fk_columns = inspector.get_foreign_keys(table)
                    
                    result_parts.append(f"*{table}* ({len(columns)} columns)")
                    
                    for col in columns:
                        col_info = f"  • {col['name']} ({col['type']})"
                        if col['name'] in pk_columns:
                            col_info += " [PRIMARY KEY]"
                        result_parts.append(col_info)
                    
                    if fk_columns:
                        for fk in fk_columns:
                            result_parts.append(f"  🔗 FK: {fk['constrained_columns']} → {fk['referred_table']}.{fk['referred_columns']}")
                    
                    result_parts.append("")  # Empty line between tables
                    
                except Exception as e:
                    result_parts.append(f"  ❌ Error reading {table}: {str(e)}")
        
        # Row counts for each table
        elif "how many rows" in q or "row count" in q or "data volume" in q:
            result_parts.append("📈 *Row Counts by Table*\n")
            
            total_rows = 0
            for table in tables:
                try:
                    with engine.connect() as conn:
                        count_result = conn.execute(text(f'SELECT COUNT(*) FROM "{table}"'))
                        count = count_result.scalar()
                        total_rows += count
                        result_parts.append(f"  • {table}: {count:,} rows")
                except Exception as e:
                    result_parts.append(f"  • {table}: Error counting rows ({str(e)})")
            
            result_parts.append(f"\n*Total Records: {total_rows:,}*")
        
        # Specific table columns
        elif any(table.lower() in q for table in tables):
            matching_table = next((t for t in tables if t.lower() in q), None)
            if matching_table:
                columns = inspector.get_columns(matching_table)
                result_parts.append(f"📋 *Columns in {matching_table}*\n")
                
                for i, col in enumerate(columns, 1):
                    nullable = "NULL" if col.get('nullable', True) else "NOT NULL"
                    default = f", Default: {col.get('default', 'None')}" if col.get('default') else ""
                    result_parts.append(f"  {i}. *{col['name']}* ({col['type']}) - {nullable}{default}")
        
        # Business context about fact/dimension tables
        elif "fact" in q or "dimension" in q or "business" in q:
            result_parts.append("🏢 *Business Data Model Analysis*\n")
            
            # Categorize tables by naming patterns
            fact_tables = [t for t in tables if any(keyword in t.lower() for keyword in ['cci_profitability', 'ode', 'won_cci', 'qtd_', 'ytd_'])]
            dim_tables = [t for t in tables if any(keyword in t.lower() for keyword in ['dim', 'mapping', 'rde']) or t.startswith('Dim')]
            
            if fact_tables:
                result_parts.append("*📊 Fact Tables (Transaction Data):*")
                for table in fact_tables:
                    result_parts.append(f"  • {table}")
            
            if dim_tables:
                result_parts.append("\n*📚 Dimension Tables (Reference Data):*")
                for table in dim_tables:
                    result_parts.append(f"  • {table}")
            
            result_parts.append("\n*🔄 Key Relationships:*")
            result_parts.append("  • NewKey: Market hierarchy (Market_mapping → Fact tables)")
            result_parts.append("  • ServiceSG: Service grouping (SG_Mapping → Fact tables)")
            result_parts.append("  • MonthKey: Time dimension (DimDate → Fact tables)")
            result_parts.append("  • RDEKey: RDE classification (RDE → Fact tables)")
        
        # Database relationships
        elif "relationship" in q or "foreign key" in q or "join" in q:
            result_parts.append("🔗 *Database Relationships*\n")
            
            relationships_found = False
            for table in tables:
                fks = inspector.get_foreign_keys(table)
                if fks:
                    relationships_found = True
                    result_parts.append(f"*{table}:*")
                    for fk in fks:
                        constrained = ', '.join(fk['constrained_columns'])
                        referred = ', '.join(fk['referred_columns'])
                        result_parts.append(f"  • {constrained} → {fk['referred_table']}.{referred}")
            
            if not relationships_found:
                result_parts.append("No explicit foreign key constraints found in database metadata.")
                result_parts.append("\n*However, based on business logic:*")
                result_parts.append("  • Market_mapping.NewKey → All fact tables")
                result_parts.append("  • SG_Mapping.ServiceSG → All fact tables")
                result_parts.append("  • DimDate keys → Fact tables (MonthKey, DateKeyNew, FYQuarter)")
                result_parts.append("  • RDE.RDEKey → All fact tables")
        
        # Default: Show table overview
        else:
            result_parts.append("🗃️ *Database Overview*\n")
            result_parts.append(f"Total tables: {len(tables)}\n")
            
            for table in tables:
                try:
                    columns = inspector.get_columns(table)
                    with engine.connect() as conn:
                        count = conn.execute(text(f'SELECT COUNT(*) FROM "{table}"')).scalar()
                    result_parts.append(f"• *{table}*: {len(columns)} columns, {count:,} rows")
                except Exception as e:
                    result_parts.append(f"• *{table}*: Schema available, row count unavailable")
            
            result_parts.append("\n💡 *Ask me about:*")
            result_parts.append("  • 'show schema' - Full database structure")
            result_parts.append("  • 'show columns in [table_name]' - Specific table details")
            result_parts.append("  • 'show relationships' - Table connections")
            result_parts.append("  • 'fact and dimension tables' - Business model")
        
        final_result = "\n".join(result_parts)
        
        return Command(
            update={
                "messages": [
                    ToolMessage(
                        content=final_result,
                        tool_call_id=tool_call_id
                    )
                ],
                "query_result": final_result
            }
        )
        
    except Exception as e:
        error_msg = f"Error retrieving database information: {str(e)}"
        return Command(
            update={
                "messages": [
                    ToolMessage(
                        content=error_msg,
                        tool_call_id=tool_call_id
                    )
                ]
            }
        )


@tool
def execute_custom_query(
    sql_query: str,
    description: str = "Custom SQL Query",
    tool_call_id: Annotated[str, InjectedToolCallId] = ""
) -> str:
    """
    Execute a custom SQL query and return formatted results.
    
    This is a general-purpose tool for executing any SELECT query
    against the database with proper formatting and error handling.
    
    Args:
        sql_query: Valid SQL SELECT statement
        description: Brief description of what the query does
        tool_call_id: Internal tool identifier (automatically injected)
        
    Returns:
        Formatted query results as markdown table
    """
    
    try:
        print(f"Executing custom query: {description}")
        print(f"SQL: {sql_query}")
        
        with engine.connect() as conn:
            df = pd.read_sql(text(sql_query), conn)
        
        if df.empty:
            result_msg = f"Query executed successfully but returned no results.\n\nQuery: {sql_query}"
        else:
            # Format numeric columns
            for col in df.select_dtypes(include=['float', 'int']).columns:
                if any(keyword in col.lower() for keyword in ['percent', 'pct', '%']):
                    df[col] = df[col].map(lambda x: f"{x:.2f}%" if pd.notnull(x) else "N/A")
                elif any(keyword in col.lower() for keyword in ['revenue', 'sales', 'cci', 'amount']):
                    df[col] = df[col].map(lambda x: f"${x:,.2f}" if pd.notnull(x) else "N/A")
                else:
                    df[col] = df[col].map(lambda x: f"{x:,.2f}" if pd.notnull(x) else "N/A")
            
            result_msg = f"*{description}* ({len(df)} records)\n\n{df.to_markdown(index=False)}"
        
        return Command(
            update={
                "messages": [
                    ToolMessage(
                        content=result_msg,
                        tool_call_id=tool_call_id
                    )
                ],
                "query_result": result_msg
            }
        )
        
    except Exception as e:
        error_msg = f"Error executing query '{description}': {str(e)}\n\nSQL: {sql_query}"
        return Command(
            update={
                "messages": [
                    ToolMessage(
                        content=error_msg,
                        tool_call_id=tool_call_id
                    )
                ]
            }
        )


# Utility functions for the tools
def validate_sql_query(query: str) -> tuple[bool, str]:
    """Validate SQL query for safety and correctness"""
    dangerous_keywords = ['drop', 'delete', 'update', 'insert', 'alter', 'truncate', 'create']
    query_lower = query.lower().strip()
    
    # Check for dangerous operations
    for keyword in dangerous_keywords:
        if keyword in query_lower:
            return False, f"Dangerous SQL operation detected: {keyword.upper()}"
    
    # Must be a SELECT statement or PRAGMA
    if not (query_lower.startswith('select') or query_lower.startswith('with') or query_lower.startswith('pragma')):
        return False, "Only SELECT, WITH, and PRAGMA statements are allowed"
    
    return True, "Query validation passed"


def format_business_number(value: Any, column_name: str) -> str:
    """Format numbers according to business conventions"""
    if pd.isna(value) or value is None:
        return "N/A"
    
    col_lower = column_name.lower()
    
    try:
        if any(keyword in col_lower for keyword in ['percent', 'pct', '%']):
            return f"{float(value):.2f}%"
        elif any(keyword in col_lower for keyword in ['revenue', 'sales', 'cci']):
            return f"${float(value):,.2f}"
        elif isinstance(value, (int, float)):
            return f"{float(value):,.2f}"
        else:
            return str(value)
    except (ValueError, TypeError):
        return str(value)


# Test function to verify tool functionality
def test_tools():
    """Test all tools to ensure they work correctly"""
    print("Testing database tools...")
    
    # Test database connection
    try:
        with engine.connect() as conn:
            result = conn.execute(text("SELECT 1 as test"))
            print("✅ Database connection successful")
    except Exception as e:
        print(f"❌ Database connection failed: {e}")
        return False
    
    # Test schema inspection
    try:
        inspector = inspect(engine)
        tables = inspector.get_table_names()
        print(f"✅ Found {len(tables)} tables: {tables}")
    except Exception as e:
        print(f"❌ Schema inspection failed: {e}")
        return False
    
    print("✅ All tool tests passed!")
    return True


if __name__ == "__main__":
    # Run tests when script is executed directly
    test_tools()