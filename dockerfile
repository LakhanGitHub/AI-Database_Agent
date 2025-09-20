#use python
FROM python:3.13.5-slim

#set working directory
WORKDIR /app
#copy requirements
COPY requirements.txt .

#install pytion dependencies
RUN pip3 install --no-cache-dir -r requirements.txt

#copy application code
COPY . .

#expose port
EXPOSE 8501
#command to run application
CMD ["streamlit","run","Agents/frontend.py","--server.port=8501", "--server.address=0.0.0.0"]