"""
DDMacBot Chat Page - Template-Based Proposal Export

This page provides:
1. Thread management (create, select, delete)
2. File upload to vector store
3. Simple chat interface with OpenAI Assistant
4. Template-based DDMac proposal generation

TEMPLATE SETUP:
To enable proposal export, you need to:
1. Create a .docx template file containing the placeholders
2. Set the TEMPLATE_PATH variable to point to your template file
3. The template should contain these placeholders:
   - TO_PLACE_HOLDER
   - ATTN_PLACE_HOLDER
   - PROJECT_PLACE_HOLDER
   - DATE_PLACE_HOLDER
   - BASIS_1_PLACE_HOLDER, BASIS_2_PLACE_HOLDER, BASIS_3_PLACE_HOLDER
   - COSTNAME_1_PLACE_HOLDER, COSTVALUE_1_PLACE_HOLDER
   - COSTNAME_2_PLACE_HOLDER, COSTVALUE_2_PLACE_HOLDER
   - COSTTOTAL_PLACE_HOLDER
   - NOT_INCLUDED_1_PLACE_HOLDER, NOT_INCLUDED_2_PLACE_HOLDER, NOT_INCLUDED_3_PLACE_HOLDER
   - QUALIFICATIONS_1, QUALIFICATIONS_2

PROPOSAL GENERATION PROCESS:
1. User has conversation about project requirements
2. AI extracts relevant information from conversation
3. AI searches vector store for similar proposal data
4. AI returns structured dictionary with placeholder values
5. Template placeholders are replaced with extracted values
6. User downloads completed proposal document

The chat integrates with the main workflow by using the project's dedicated assistant
when available (from Home.py processing), otherwise falls back to default assistant.
"""

import streamlit as st
import os
import ast
import re
from datetime import datetime
from openai import OpenAI
import tempfile
import pandas as pd
import zipfile
from pathlib import Path
from supabase import create_client
import io

# Optional docx export support
try:
    from docx import Document
    _DOCX_AVAILABLE = True
except ImportError:
    Document = None
    _DOCX_AVAILABLE = False

# Set page configuration
st.set_page_config(
    page_title="AI Chat - AccuBid Converter",
    page_icon="🤖",
    layout="wide"
)

# Initialize session state
if 'threads' not in st.session_state:
    st.session_state.threads = {}
if 'current_thread_id' not in st.session_state:
    st.session_state.current_thread_id = None
if 'current_thread_name' not in st.session_state:
    st.session_state.current_thread_name = None
if 'messages' not in st.session_state:
    st.session_state.messages = []
if 'extracted_definitions' not in st.session_state:
    st.session_state.extracted_definitions = None
if 'show_knowledge_preview' not in st.session_state:
    st.session_state.show_knowledge_preview = False
if 'db_threads_loaded' not in st.session_state:
    st.session_state.db_threads_loaded = False
if 'assistant' not in st.session_state:
    st.session_state.assistant = None
if 'current_model' not in st.session_state:
    st.session_state.current_model = None
if 'export_selection_cache' not in st.session_state:
    st.session_state.export_selection_cache = {}

# Vector Store ID (updated)
VECTOR_STORE_ID = 'vs_68ae87ecc2b48191b4c69f18f0045482'

# Assistant IDs
# Primary chat assistant (updated)
MAIN_ASSISTANT_ID = "asst_8vZFy0LXHlXo7gDF6hYJ0jXk"
# Knowledge extraction assistant (unchanged per instructions)
KNOWLEDGE_EXTRACTION_ASSISTANT_ID = "asst_eroB2BdDIRXlR7SikvVV7OgP"

# Model options for governance
MODEL_OPTIONS = [
    "gpt-4o",
    "gpt-4.1",
    "gpt-4.1-mini",
    "gpt-4o-mini",
]

# Supabase configuration (expects SUPABASE_URL / SUPABASE_KEY in secrets)
SUPABASE_THREADS_TABLE = "DDM_threads"  # independent table
try:
    supabase_url = st.secrets["SUPABASE_URL"]
    supabase_key = st.secrets["SUPABASE_KEY"]
    supabase = create_client(supabase_url, supabase_key)
except Exception as e:
    supabase = None
    st.warning("Supabase credentials missing; thread persistence disabled.")

# Create upload directory
UPLOAD_FOLDER = os.path.join(os.getcwd(), "temp")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

# Placeholders for DDMac proposal template
PLACEHOLDERS = [
    'TO_PLACE_HOLDER',
    'ATTN_PLACE_HOLDER',
    'PROJECT_PLACE_HOLDER',
    'DATE_PLACE_HOLDER',
    'BASIS_1_PLACE_HOLDER',
    'BASIS_2_PLACE_HOLDER',
    'BASIS_3_PLACE_HOLDER',
    'COSTNAME_1_PLACE_HOLDER',
    'COSTVALUE_1_PLACE_HOLDER',
    'COSTNAME_2_PLACE_HOLDER',
    'COSTVALUE_2_PLACE_HOLDER',
    'COSTTOTAL_PLACE_HOLDER',
    'NOT_INCLUDED_1_PLACE_HOLDER',
    'NOT_INCLUDED_2_PLACE_HOLDER',
    'NOT_INCLUDED_3_PLACE_HOLDER',
    'QUALIFICATIONS_1',
    'QUALIFICATIONS_2'
]

# Path to DDMac proposal template (to be configured manually)
TEMPLATE_PATH = "./resources/prompts/DDMAC_PROP_TEMPLATE.docx"

def update_template_path(new_path):
    """Helper function to update template path (for manual configuration)"""
    global TEMPLATE_PATH
    if new_path and os.path.exists(new_path):
        TEMPLATE_PATH = new_path
        return True
    return False

def validate_template(template_path):
    """Validate that template contains all required placeholders"""
    if not _DOCX_AVAILABLE:
        return False, "python-docx not available"
    
    if not template_path or not os.path.exists(template_path):
        return False, "Template file not found"
    
    try:
        doc = Document(template_path)
        
        # Extract all text from document
        full_text = ""
        for paragraph in doc.paragraphs:
            full_text += paragraph.text + " "
        
        for table in doc.tables:
            for row in table.rows:
                for cell in row.cells:
                    full_text += cell.text + " "
        
        # Check for missing placeholders
        missing_placeholders = []
        for placeholder in PLACEHOLDERS:
            if placeholder not in full_text:
                missing_placeholders.append(placeholder)
        
        if missing_placeholders:
            return False, f"Missing placeholders: {', '.join(missing_placeholders)}"
        
        return True, "Template validated successfully"
        
    except Exception as e:
        return False, f"Error validating template: {str(e)}"

def get_client():
    """Get or create OpenAI client"""
    if 'openai_client' not in st.session_state:
        try:
            st.session_state.openai_client = OpenAI(
                api_key=os.getenv('OPENAI_API_KEY'),
                max_retries=3,
                timeout=20.0
            )
        except Exception as e:
            st.error(f"Error initializing OpenAI client: {str(e)}")
            return None
    return st.session_state.openai_client

def get_main_assistant():
    """Retrieve & cache main assistant for model governance"""
    client = get_client()
    if not client:
        return None
    if not st.session_state.assistant:
        try:
            st.session_state.assistant = client.beta.assistants.retrieve(MAIN_ASSISTANT_ID)
            st.session_state.current_model = getattr(st.session_state.assistant, 'model', None)
        except Exception as e:
            st.error(f"Failed to load assistant: {e}")
            return None
    return st.session_state.assistant

def load_threads_from_db():
    """Load persisted threads from Supabase (table has only thread_id)."""
    if not supabase or st.session_state.db_threads_loaded:
        return
    try:
        response = supabase.table(SUPABASE_THREADS_TABLE).select("thread_id").execute()
        client = get_client()
        if not client:
            return
        for record in response.data:
            thread_id = record.get('thread_id')
            if not thread_id or thread_id in st.session_state.threads:
                continue
            try:
                thread = client.beta.threads.retrieve(thread_id)
                # Derive a name from first message snippet
                try:
                    msgs = client.beta.threads.messages.list(thread_id=thread_id, limit=1, order="asc")
                    if msgs.data:
                        snippet = msgs.data[0].content[0].text.value[:50]
                        name = snippet + ("..." if len(snippet) == 50 else "")
                    else:
                        name = f"Thread {thread_id[:8]}"
                except Exception:
                    name = f"Thread {thread_id[:8]}"
                st.session_state.threads[thread_id] = { 'thread': thread, 'name': name }
            except Exception:
                continue
        st.session_state.db_threads_loaded = True
    except Exception as e:
        st.error(f"Error loading threads: {e}")

def persist_thread(thread_id, name):
    if not supabase:
        return
    try:
        supabase.table(SUPABASE_THREADS_TABLE).insert({"thread_id": thread_id}).execute()
    except Exception:
        pass

def delete_thread_db(thread_id):
    if not supabase:
        return
    try:
        supabase.table(SUPABASE_THREADS_TABLE).delete().eq("thread_id", thread_id).execute()
    except Exception:
        pass

def create_thread(name=""):
    """Create a new thread with OpenAI"""
    try:
        client = get_client()
        if not client:
            return None, None
        if not name or name.strip() == '':
            name = f"Thread {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
        thread = client.beta.threads.create()
        st.session_state.threads[thread.id] = {'thread': thread, 'name': name}
        persist_thread(thread.id, name)
        return thread.id, name
    except Exception as e:
        st.error(f"Error creating thread: {str(e)}")
        return None, None

def delete_thread(thread_id):
    """Delete a thread"""
    try:
        if thread_id in st.session_state.threads:
            del st.session_state.threads[thread_id]
            if st.session_state.current_thread_id == thread_id:
                st.session_state.current_thread_id = None
                st.session_state.current_thread_name = None
                st.session_state.messages = []
            delete_thread_db(thread_id)
            return True
        return False
    except Exception as e:
        st.error(f"Error deleting thread: {str(e)}")
        return False

def get_threads():
    """Get list of all threads"""
    return [
        {'id': thread_id, 'name': info['name']} 
        for thread_id, info in st.session_state.threads.items()
    ]

def process_excel_to_markdown(uploaded_file):
    """Convert Excel file to markdown for vector store upload with chunking strategy"""
    try:
        # Read Excel file
        if uploaded_file.name.endswith('.csv'):
            df = pd.read_csv(uploaded_file)
            sheet_data = {'Sheet1': df}
        else:
            xls = pd.ExcelFile(uploaded_file)
            sheet_data = {}
            for sheet_name in xls.sheet_names:
                df = pd.read_excel(xls, sheet_name=sheet_name)
                sheet_data[sheet_name] = df
        
        # Chunking strategy
        markdown_content = ""
        char_count = 0
        chunk_size = 1000
        
        def add_context_marker():
            return f"\n\n<!-- CONTEXT: File: {uploaded_file.name} | Type: {'CSV' if uploaded_file.name.endswith('.csv') else 'Excel'} | Uploaded: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} -->\n\n"
        
        # Generate header
        header = f"""# {uploaded_file.name} - Data Analysis

**Uploaded:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
**File Type:** {'CSV' if uploaded_file.name.endswith('.csv') else 'Excel'}
**Total Sheets:** {len(sheet_data)}

---

"""
        
        markdown_content += header
        char_count += len(header)
        
        if char_count >= chunk_size:
            markdown_content += add_context_marker()
            char_count = 0
        
        # Process each sheet
        for sheet_name, df in sheet_data.items():
            sheet_section = f"""## {sheet_name}

### Data Summary
- **Total Rows:** {len(df)}
- **Total Columns:** {len(df.columns)}
- **Columns:** {', '.join(df.columns.tolist())}

### Data Content

"""
            markdown_content += sheet_section
            char_count += len(sheet_section)
            
            if char_count >= chunk_size:
                markdown_content += add_context_marker()
                char_count = 0
            
            # Convert DataFrame to markdown table with chunking
            try:
                df_clean = df.fillna('')
                
                if len(df_clean) <= 50:
                    # Small table - include everything
                    table_markdown = df_clean.to_markdown(index=False)
                    markdown_content += table_markdown + "\n\n"
                    char_count += len(table_markdown) + 2
                    
                    if char_count >= chunk_size:
                        markdown_content += add_context_marker()
                        char_count = 0
                else:
                    # Large table - chunk it into smaller pieces
                    chunk_rows = 25
                    total_rows = len(df_clean)
                    
                    for start_idx in range(0, total_rows, chunk_rows):
                        end_idx = min(start_idx + chunk_rows, total_rows)
                        df_chunk = df_clean.iloc[start_idx:end_idx]
                        
                        chunk_header = f"\n**Rows {start_idx + 1} to {end_idx} of {total_rows}:**\n\n"
                        markdown_content += chunk_header
                        char_count += len(chunk_header)
                        
                        chunk_markdown = df_chunk.to_markdown(index=False)
                        markdown_content += chunk_markdown + "\n\n"
                        char_count += len(chunk_markdown) + 2
                        
                        if char_count >= chunk_size or end_idx < total_rows:
                            markdown_content += add_context_marker()
                            char_count = 0
                
            except Exception as e:
                error_msg = f"*Error converting table to markdown: {str(e)}*\n\n"
                markdown_content += error_msg
                char_count += len(error_msg)
            
            # Add numeric summary if applicable
            numeric_cols = df.select_dtypes(include=['number']).columns
            if len(numeric_cols) > 0:
                stats_section = f"""### {sheet_name} - Numeric Summary

"""
                for col in numeric_cols:
                    try:
                        stats = f"""**{col}:**
- Sum: {df[col].sum():,.2f}
- Average: {df[col].mean():.2f}
- Min: {df[col].min():.2f}
- Max: {df[col].max():.2f}

"""
                        stats_section += stats
                    except:
                        continue
                
                markdown_content += stats_section
                char_count += len(stats_section)
                
                if char_count >= chunk_size:
                    markdown_content += add_context_marker()
                    char_count = 0
            
            markdown_content += "---\n\n"
            char_count += 5
        
        # Add final context marker if needed
        if char_count > 0:
            markdown_content += add_context_marker()
        
        return markdown_content
        
    except Exception as e:
        st.error(f"Error processing Excel file: {str(e)}")
        return None

def process_uploaded_file(uploaded_file):
    """Handle single file upload (Excel conversion or direct) to vector store"""
    try:
        if uploaded_file is None:
            return False
            
        client = get_client()
        if not client:
            return False
        file_batch = None
        # Check if it's an Excel/CSV file that needs conversion
        if uploaded_file.name.endswith(('.xlsx', '.xls', '.csv')):
            # Convert to markdown first
            markdown_content = process_excel_to_markdown(uploaded_file)
            if not markdown_content:
                return False
            
            # Save markdown temporarily
            temp_path = os.path.join(UPLOAD_FOLDER, f"{uploaded_file.name}.md")
            with open(temp_path, "w", encoding='utf-8') as f:
                f.write(markdown_content)
            
            # Upload markdown to vector store
            with open(temp_path, "rb") as f:
                file_batch = client.vector_stores.file_batches.upload_and_poll(
                    vector_store_id=VECTOR_STORE_ID,
                    files=[f]
                )
        else:
            # Handle other file types (PDF, TXT, MD, DOCX) directly
            temp_path = os.path.join(UPLOAD_FOLDER, uploaded_file.name)
            with open(temp_path, "wb") as f:
                f.write(uploaded_file.getbuffer())

            # Upload to vector store
            with open(temp_path, "rb") as f:
                file_batch = client.vector_stores.file_batches.upload_and_poll(
                    vector_store_id=VECTOR_STORE_ID,
                    files=[f]
                )

        # Clean up
        os.remove(temp_path)
        if file_batch and file_batch.status == "completed":
            return True
        return False
    except Exception as e:
        st.error(f"Error uploading file: {str(e)}")
        try:
            if 'temp_path' in locals() and os.path.exists(temp_path):
                os.remove(temp_path)
        except Exception:
            pass
        return False

def process_multiple_files(files):
    """Process multiple uploaded files (non-zip). Returns summary dict."""
    success = 0
    total = 0
    for f in files:
        total += 1
        if process_uploaded_file(f):
            success += 1
    return {"total": total, "successful": success, "failed": total - success}

def process_zip_file(zip_file):
    """Extract and process supported files inside a ZIP."""
    extract_dir = tempfile.mkdtemp()
    success = 0
    total = 0
    zip_path = os.path.join(UPLOAD_FOLDER, zip_file.name)
    try:
        with open(zip_path, 'wb') as f:
            f.write(zip_file.getbuffer())
        with zipfile.ZipFile(zip_path, 'r') as zf:
            zf.extractall(extract_dir)
        # Walk extracted
        for root, _, files in os.walk(extract_dir):
            for filename in files:
                ext = Path(filename).suffix.lower()
                if ext in ['.pdf', '.txt', '.md', '.docx', '.xlsx', '.xls', '.csv']:
                    total += 1
                    file_path = os.path.join(root, filename)
                    # Wrap file to mimic UploadedFile API
                    class _FileObj:
                        def __init__(self, path, name):
                            self.path = path
                            self.name = name
                            with open(path, 'rb') as rf:
                                self._bytes = rf.read()
                        def getbuffer(self):
                            return self._bytes
                    wrapper = _FileObj(file_path, filename)
                    if process_uploaded_file(wrapper):
                        success += 1
        return {"total": total, "successful": success, "failed": total - success}
    except Exception as e:
        st.error(f"Error processing ZIP: {e}")
        return {"total": 0, "successful": 0, "failed": 0}
    finally:
        if os.path.exists(zip_path):
            os.remove(zip_path)
        try:
            import shutil
            shutil.rmtree(extract_dir, ignore_errors=True)
        except Exception:
            pass

def load_thread_messages(thread_id):
    """Hydrate session_state.messages from OpenAI for a given thread."""
    try:
        if not thread_id or thread_id not in st.session_state.threads:
            st.session_state.messages = []
            return
        client = get_client()
        if not client:
            return
        msgs = client.beta.threads.messages.list(thread_id=thread_id, order="asc")
        st.session_state.messages = []
        for msg in msgs.data:
            content = msg.content[0].text.value if msg.content else ""
            st.session_state.messages.append({"role": msg.role, "content": content})
    except Exception as e:
        st.error(f"Failed to load messages: {e}")
        st.session_state.messages = []

def extract_placeholder_values_from_thread():
    """Extract values for placeholders from current thread using AI assistant."""
    try:
        if not st.session_state.current_thread_id:
            return None, "No active thread selected"
        
        client = get_client()
        if not client:
            return None, "OpenAI client not available"
        
        # Get full conversation history
        thread_id = st.session_state.current_thread_id
        thread_messages = st.session_state.messages
        
        # Compile conversation history
        conversation_text = ""
        for msg in thread_messages:
            conversation_text += f"{msg['role'].upper()}: {msg['content']}\n\n"
        
        # Create extraction prompt
        extraction_prompt = f"""
You are a data extraction assistant. Your task is to extract information from the conversation history and return ONLY a Python dictionary with specific placeholder values.

CONVERSATION HISTORY:
{conversation_text}

REQUIRED OUTPUT FORMAT:
You must return ONLY a Python dictionary in this exact format with these exact keys. Do not include any other text, explanations, or formatting.

{{
    "TO_PLACE_HOLDER": "extracted_value_or_empty_string",
    "ATTN_PLACE_HOLDER": "extracted_value_or_empty_string", 
    "PROJECT_PLACE_HOLDER": "extracted_value_or_empty_string",
    "DATE_PLACE_HOLDER": "extracted_value_or_empty_string",
    "BASIS_1_PLACE_HOLDER": "extracted_value_or_empty_string",
    "BASIS_2_PLACE_HOLDER": "extracted_value_or_empty_string", 
    "BASIS_3_PLACE_HOLDER": "extracted_value_or_empty_string",
    "COSTNAME_1_PLACE_HOLDER": "extracted_value_or_empty_string",
    "COSTVALUE_1_PLACE_HOLDER": "extracted_value_or_empty_string",
    "COSTNAME_2_PLACE_HOLDER": "extracted_value_or_empty_string",
    "COSTVALUE_2_PLACE_HOLDER": "extracted_value_or_empty_string", 
    "COSTTOTAL_PLACE_HOLDER": "extracted_value_or_empty_string",
    "NOT_INCLUDED_1_PLACE_HOLDER": "extracted_value_or_empty_string",
    "NOT_INCLUDED_2_PLACE_HOLDER": "extracted_value_or_empty_string",
    "NOT_INCLUDED_3_PLACE_HOLDER": "extracted_value_or_empty_string",
    "QUALIFICATIONS_1": "extracted_value_or_empty_string",
    "QUALIFICATIONS_2": "extracted_value_or_empty_string"
}}

EXTRACTION RULES:
1. First look for information directly provided by the user in the conversation. Understand how all these place holders are used in other such proposals.
2. If not found directly, use your knowledge base and vector store to find similar information from comparable proposals
3. Use your knowledge of electrical/construction proposals to provide reasonable defaults
4. If no relevant information can be found, use an empty string ""
5. For DATE_PLACE_HOLDER, use today's date if not specified: {datetime.now().strftime('%B %d, %Y')}
6. Return ONLY the dictionary, no additional text or explanation
"""

        # Create a temporary thread for extraction to avoid polluting the main thread
        extraction_thread = client.beta.threads.create()
        
        # Send extraction request
        client.beta.threads.messages.create(
            thread_id=extraction_thread.id,
            role="user", 
            content=extraction_prompt
        )
        
        # Run with main assistant
        run = client.beta.threads.runs.create_and_poll(
            thread_id=extraction_thread.id,
            assistant_id=MAIN_ASSISTANT_ID
        )
        
        # Get response
        messages = client.beta.threads.messages.list(thread_id=extraction_thread.id)
        if messages.data:
            response = messages.data[0].content[0].text.value
            
            # Clean up extraction thread
            try:
                client.beta.threads.delete(extraction_thread.id)
            except:
                pass
            
            # Parse the dictionary response
            import ast
            try:
                placeholder_dict = ast.literal_eval(response.strip())
                return placeholder_dict, None
            except:
                # If parsing fails, try to extract the dictionary from the response
                import re
                dict_match = re.search(r'\{.*\}', response, re.DOTALL)
                if dict_match:
                    try:
                        placeholder_dict = ast.literal_eval(dict_match.group())
                        return placeholder_dict, None
                    except:
                        pass
                return None, "Failed to parse AI response into dictionary format"
        
        return None, "No response from AI assistant"
        
    except Exception as e:
        return None, f"Error extracting placeholder values: {str(e)}"

def replace_placeholders_in_template(placeholder_dict, template_path):
    """Replace placeholders in template document with extracted values."""
    if not _DOCX_AVAILABLE:
        return None, "python-docx not installed"
    
    if not template_path or not os.path.exists(template_path):
        return None, "Template file not found"
    
    try:
        # Load template document
        doc = Document(template_path)
        
        # Replace placeholders in paragraphs
        for paragraph in doc.paragraphs:
            for placeholder in PLACEHOLDERS:
                if placeholder in paragraph.text:
                    placeholder_value = placeholder_dict.get(placeholder, "")
                    paragraph.text = paragraph.text.replace(placeholder, placeholder_value)
        
        # Replace placeholders in tables
        for table in doc.tables:
            for row in table.rows:
                for cell in row.cells:
                    for placeholder in PLACEHOLDERS:
                        if placeholder in cell.text:
                            placeholder_value = placeholder_dict.get(placeholder, "")
                            cell.text = cell.text.replace(placeholder, placeholder_value)
        
        # Save to BytesIO
        output = io.BytesIO()
        doc.save(output)
        output.seek(0)
        
        return output, None
        
    except Exception as e:
        return None, f"Error processing template: {str(e)}"

def export_ddmac_proposal():
    """Export DDMac proposal using template and AI-extracted values."""
    if not TEMPLATE_PATH:
        return None, "Template path not configured. Please add template file path."
    
    # Extract placeholder values from conversation
    with st.spinner("Extracting proposal information from conversation..."):
        placeholder_dict, error = extract_placeholder_values_from_thread()
    
    if error:
        return None, error
    
    if not placeholder_dict:
        return None, "Failed to extract proposal information"
    
    # Replace placeholders in template
    with st.spinner("Generating proposal document..."):
        doc_output, error = replace_placeholders_in_template(placeholder_dict, TEMPLATE_PATH)
    
    if error:
        return None, error
    
    if not doc_output:
        return None, "Failed to generate proposal document"
    
    # Generate filename
    project_name = placeholder_dict.get('PROJECT_PLACE_HOLDER', 'proposal')
    project_name = "".join(c for c in project_name if c.isalnum() or c in (' ', '-', '_')).strip()
    if not project_name:
        project_name = "proposal"
    
    filename = f"ddmac_proposal_{project_name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.docx"
    
    return doc_output, filename

def ask_question(question, thread_id):
    """Send question to assistant and get response"""
    try:
        if not question or not thread_id:
            return None
        if thread_id not in st.session_state.threads:
            return None

        client = get_client()
        if not client:
            return None

        thread = st.session_state.threads[thread_id]['thread']
       
        
        # Create message
        message = client.beta.threads.messages.create(
            thread_id=thread.id,
            role="user",
            content=question
        )

        # Run assistant with enhanced instructions for knowledge-aware responses
      
        
        run = client.beta.threads.runs.create_and_poll(
            thread_id=thread.id,
            assistant_id=MAIN_ASSISTANT_ID,
        )

        # Get final response
        messages = client.beta.threads.messages.list(
            thread_id=thread.id
        )
        
        return messages.data[0].content[0].text.value

    except Exception as e:
        st.error(f"Error processing question: {str(e)}")
        return None

def extract_thread_history(thread_id):
    """Extract full conversation history from a thread"""
    try:
        if thread_id not in st.session_state.threads:
            return None
            
        client = get_client()
        if not client:
            return None
            
        thread = st.session_state.threads[thread_id]['thread']
        
        # Get all messages from the thread
        messages = client.beta.threads.messages.list(
            thread_id=thread.id,
            order="asc"  # Get in chronological order
        )
        
        # Format conversation history
        conversation_text = ""
        for message in messages.data:
            role = message.role.capitalize()
            content = message.content[0].text.value
            conversation_text += f"{role}: {content}\n\n"
        
        return conversation_text
        
    except Exception as e:
        st.error(f"Error extracting thread history: {str(e)}")
        return None

def extract_technical_knowledge(chat_history, thread_name):
    """Send chat history to knowledge extraction assistant capturing definitions & user instructions."""
    try:
        client = get_client()
        if not client:
            return None
        extraction_thread = client.beta.threads.create()
        extraction_prompt = f"""
Analyze the following conversation and extract:
1. USER-SPECIFIED INSTRUCTIONS or TRIGGERS where the user tells the bot to remember preferences or behaviors (e.g., "When I say X do Y", "Remember that...", "In future, always...", "Treat 'FEEDER' as ..."). These are operational instructions, not definitions.

STRICT RULES:
- Only include items actually mentioned / defined here.
- Do NOT invent domain knowledge.
- For instructions, capture the trigger phrase and intended behavior.
- If something could be both a term and an instruction, list it only as an instruction.

OUTPUT FORMAT (no extra commentary):
For technical definitions:
**Term**: Definition as explained in the conversation

For user instructions / triggers:
**Instruction (Trigger: "<user phrase>")**: The user wants <behavior/response>

If neither definitions nor instructions were found, respond exactly with:
No technical definitions or user instructions found in this conversation.

Conversation:
{chat_history}
"""
        client.beta.threads.messages.create(
            thread_id=extraction_thread.id,
            role="user",
            content=extraction_prompt
        )
        client.beta.threads.runs.create_and_poll(
            thread_id=extraction_thread.id,
            assistant_id=KNOWLEDGE_EXTRACTION_ASSISTANT_ID
        )
        messages = client.beta.threads.messages.list(thread_id=extraction_thread.id)
        return messages.data[0].content[0].text.value
    except Exception as e:
        st.error(f"Error extracting technical knowledge: {str(e)}")
        return None

def upload_definitions_to_vector_store(definitions, thread_name):
    """Upload extracted definitions to vector store as markdown"""
    try:
        client = get_client()
        if not client:
            return False
            
        # Create markdown content
        timestamp = datetime.now().strftime('%Y-%m-%d_%H-%M-%S')
        markdown_content = f"""# Technical Definitions from Conversation

**Source Thread:** {thread_name}
**Extracted Date:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
**Type:** Conversational Knowledge Extraction

---

## Definitions & User Instructions

{definitions}

---

*This document contains technical definitions and terminology extracted from user conversations to build persistent knowledge for the AccuBid AI assistant.*
"""
        
        # Save to temporary file
        temp_filename = f"Technical_Definitions_{timestamp}.md"
        temp_path = os.path.join(UPLOAD_FOLDER, temp_filename)
        
        with open(temp_path, "w", encoding='utf-8') as f:
            f.write(markdown_content)
        
        # Upload to vector store
        with open(temp_path, "rb") as f:
            file_batch = client.vector_stores.file_batches.upload_and_poll(
                vector_store_id=VECTOR_STORE_ID,
                files=[f]
            )
        
        # Clean up
        os.remove(temp_path)
        
        return file_batch.status == "completed"
        
    except Exception as e:
        st.error(f"Error uploading definitions to vector store: {str(e)}")
        if 'temp_path' in locals() and os.path.exists(temp_path):
            os.remove(temp_path)
        return False

# Page UI
st.title("🤖 AI Chat Assistant")
st.caption("Chat with your AccuBid documents using AI")

# Initial load: persistent threads & assistant
if not st.session_state.db_threads_loaded:
    load_threads_from_db()
get_main_assistant()

# Sidebar
with st.sidebar:
    st.header(" Model & Threads")
    # Model Governance
    current_model = st.session_state.get('current_model')
    model_choice = st.selectbox("Assistant Model", MODEL_OPTIONS, index=MODEL_OPTIONS.index(current_model) if current_model in MODEL_OPTIONS else 0)
    if st.button("Update Model", use_container_width=True):
        if not st.session_state.assistant:
            st.error("Assistant not loaded")
        elif model_choice == current_model:
            st.info("Model unchanged")
        else:
            with st.spinner(f"Updating model to {model_choice}..."):
                try:
                    client = get_client()
                    updated = client.beta.assistants.update(MAIN_ASSISTANT_ID, model=model_choice)
                    st.session_state.assistant = updated
                    st.session_state.current_model = getattr(updated, 'model', model_choice)
                    st.success(f"Updated to {st.session_state.current_model}")
                except Exception as e:
                    st.error(f"Update failed: {e}")
    st.caption(f"Current model: {st.session_state.get('current_model') or 'unknown'}")

    # Template Configuration
    st.markdown("---")
    st.subheader("📋 Template Configuration")
    if TEMPLATE_PATH and os.path.exists(TEMPLATE_PATH):
        st.success(f"✅ Template found: {os.path.basename(TEMPLATE_PATH)}")
        
        # Validate template
        is_valid, validation_msg = validate_template(TEMPLATE_PATH)
        if is_valid:
            st.success(f"✅ {validation_msg}")
        else:
            st.error(f"❌ {validation_msg}")
    else:
        st.warning("⚠️ Template not configured")
        st.caption("Add template path in TEMPLATE_PATH variable")
        if st.button("📖 View Setup Instructions"):
            st.info("Check template_example.md in the DDMacBot folder for setup instructions")

    st.subheader("Conversation Threads")
    new_thread_name = st.text_input("New Thread Name (optional)")
    if st.button("➕ Create Thread", use_container_width=True):
        tid, tname = create_thread(new_thread_name)
        if tid:
            st.session_state.current_thread_id = tid
            st.session_state.current_thread_name = tname
            st.session_state.messages = []
            st.success(f"Created: {tname}")

    threads = get_threads()
    if threads:
        options = {t['name']: t['id'] for t in threads}
        selected = st.selectbox("Select Thread", list(options.keys()), key="thread_selector")
        if selected:
            new_tid = options[selected]
            if new_tid != st.session_state.current_thread_id:
                st.session_state.current_thread_id = new_tid
                st.session_state.current_thread_name = selected
                load_thread_messages(new_tid)
        if st.button("🗑️ Delete Current Thread", use_container_width=True):
            if st.session_state.current_thread_id and delete_thread(st.session_state.current_thread_id):
                st.success("Thread deleted")
                st.rerun()

    # Knowledge Extraction
    st.markdown("---")
    st.subheader("🧠 Knowledge Extraction")
    if st.session_state.current_thread_id and len([m for m in st.session_state.messages if m['role'] == 'assistant']) > 0:
        if st.button("Extract Technical Definitions", use_container_width=True):
            with st.spinner("Extracting definitions..."):
                chat_history = extract_thread_history(st.session_state.current_thread_id)
                if chat_history:
                    defs = extract_technical_knowledge(chat_history, st.session_state.current_thread_name)
                    if defs and "No technical definitions" not in defs:
                        st.session_state.extracted_definitions = defs
                        st.session_state.show_knowledge_preview = True
                        st.rerun()
                    else:
                        st.info("No technical definitions found.")
                else:
                    st.error("Failed to load conversation.")

    # File Uploads (multi & ZIP)
    st.markdown("---")
    st.subheader("📁 File Uploads")
    uploaded_files = st.file_uploader(
        "Upload Documents (multi or ZIP)",
        type=['pdf', 'xlsx', 'xls', 'csv', 'txt', 'md', 'docx', 'zip'],
        accept_multiple_files=True
    )
    if uploaded_files:
        if len(uploaded_files) == 1 and uploaded_files[0].name.lower().endswith('.zip'):
            with st.spinner("Processing ZIP archive..."):
                res = process_zip_file(uploaded_files[0])
            if res['successful']:
                st.success(f"Processed {res['successful']} of {res['total']} files from ZIP")
            else:
                st.error("No files processed from ZIP")
        else:
            with st.spinner(f"Processing {len(uploaded_files)} files..."):
                res = process_multiple_files(uploaded_files)
            if res['successful']:
                st.success(f"Processed {res['successful']} of {res['total']} files")
            else:
                st.error("No files processed")

    # Export Messages
    st.markdown("---")
    st.subheader("📤 Export DDMac Proposal")
    if st.session_state.current_thread_id and len([m for m in st.session_state.messages if m['role'] == 'assistant']) > 0:
        st.caption("Generate a DDMac proposal document using conversation data")
        if st.button("Generate DDMac Proposal", use_container_width=True):
            result = export_ddmac_proposal()
            if isinstance(result, tuple) and len(result) == 2:
                bio, fname = result
                if bio:
                    st.success("Proposal generated successfully!")
                    st.download_button(
                        "Download Proposal", 
                        data=bio, 
                        file_name=fname, 
                        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                    )
                else:
                    st.error(f"Failed to generate proposal: {fname}")
            else:
                st.error("Unexpected error during proposal generation")
    else:
        st.caption("Start a conversation to generate proposals.")

# Main chat interface
if st.session_state.current_thread_id:
    st.write(f"**Current Thread:** {st.session_state.current_thread_name}")
    
    # Knowledge Preview Section
    if st.session_state.show_knowledge_preview and st.session_state.extracted_definitions:
        st.markdown("---")
        st.markdown("### 🧠 Knowledge Extraction Preview")
        st.info("📋 Review the technical definitions extracted from your conversation:")
        
        with st.expander("📖 Extracted Definitions", expanded=True):
            st.markdown(st.session_state.extracted_definitions)
        
        col1, col2, col3 = st.columns(3)
        with col1:
            if st.button("✅ Save to Knowledge Base", type="primary", use_container_width=True):
                with st.spinner("💾 Uploading definitions to knowledge base..."):
                    if upload_definitions_to_vector_store(st.session_state.extracted_definitions, st.session_state.current_thread_name):
                        st.success("🎉 Knowledge successfully added to bot's memory!")
                        st.balloons()
                    else:
                        st.error("❌ Failed to upload definitions to knowledge base.")
                
                # Clear the preview
                st.session_state.show_knowledge_preview = False
                st.session_state.extracted_definitions = None
                st.rerun()
        
        with col2:
            if st.button("❌ Cancel", use_container_width=True):
                st.session_state.show_knowledge_preview = False
                st.session_state.extracted_definitions = None
                st.rerun()
        
        with col3:
            # Optional: Edit button for future enhancement
            st.button("✏️ Edit (Coming Soon)", disabled=True, use_container_width=True)
        
        st.markdown("---")
    
    # Display message history
    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.write(message["content"])

    # Chat input
    if prompt := st.chat_input("Ask about your AccuBid files or upload documents..."):
        # Show user message
        with st.chat_message("user"):
            st.write(prompt)
        st.session_state.messages.append({"role": "user", "content": prompt})

        # Get and show assistant response
        with st.spinner("🤖 AI is thinking..."):
            if response := ask_question(prompt, st.session_state.current_thread_id):
                with st.chat_message("assistant"):
                    st.write(response)
                st.session_state.messages.append({"role": "assistant", "content": response})
else:
    st.info("👈 Please select or create a thread to start chatting.")
    
    # Welcome message
    st.markdown("""
    ## Welcome to AI Chat Assistant! 🤖
    
    **Getting Started:**
    1. Create a new conversation thread in the sidebar
    2. Upload documents to add them to your knowledge base
    3. Start asking questions about your AccuBid files!
    
    **What you can do:**
    - Ask questions about uploaded documents
    - Get cost breakdowns and project insights
    - Analyze electrical estimation data
    - Upload additional files to expand the knowledge base
    
    💡 **Tip:** Upload documents here to add them to your knowledge base for AI analysis!
    """)

# # Commented out non-essential features:
# # - Chat Settings (temperature, max_tokens)
# # - Quick Prompts
# # - Export functionality
# # - Tools button
# # - File context selection with multiselect
# # - Complex CSS styling
# # - Thread message count tracking
# # - Welcome screen with examples
