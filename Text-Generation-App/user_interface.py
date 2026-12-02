"""
Streamlit AI Model Interface
A customizable Streamlit web interface for Azure AI Foundry models to complete your Text Generation App.

To use this interface with your own model:
1. Update the endpoint and api_key variables in the env file or inside the User Interface
2. Modify the system_message for your use case if you need to.
3. To Run the user interface copy and paste the following command in the terminal then press enter:
streamlit run user_interface.py

4. (Optional) Ctrl + Left Click on the localhost URL shown in your terminal to open it the interface in your browser.
"""

# --- Imports ---
import streamlit as st  # Web UI framework
import time  # Used to attach timestamps to responses
import os  # Used to read environment variables
from datetime import datetime  # Used for export file names and dates
from urllib.parse import urlparse, parse_qs, urlencode, urlunparse  # URL manipulation helpers
from azure.core.pipeline.policies import SansIOHTTPPolicy  # Base class for custom HTTP request/response hooks
from azure.ai.inference import ChatCompletionsClient  # Azure client for chat-completion models
from azure.ai.inference.models import SystemMessage, UserMessage, AssistantMessage  # Message types sent to the model
from azure.core.credentials import AzureKeyCredential  # Wraps the API key for authentication
from azure.core.exceptions import HttpResponseError  # Raised when the service returns an HTTP error
from dotenv import load_dotenv  # Loads variables from a .env file

# Load environment variables (e.g. api_key, endpoint) from the .env file into os.environ
load_dotenv()


class RemoveApiVersionPolicy(SansIOHTTPPolicy):
    """Custom HTTP policy that strips the 'api-version' query parameter from outgoing requests.
    Needed for endpoints containing '/openai/v1', which don't accept that parameter."""

    def on_request(self, request):
        # Break the request URL into its components (scheme, host, path, query, ...)
        parsed = urlparse(request.http_request.url)
        # Convert the query string into a dict of parameters
        query_params = parse_qs(parsed.query)
        # Remove 'api-version' if present (None default avoids an error if it's missing)
        query_params.pop("api-version", None)
        # Rebuild the query string from the remaining parameters
        new_query = urlencode(query_params, doseq=True)
        # Put the cleaned query back into the URL and update the request
        request.http_request.url = urlunparse(parsed._replace(query=new_query))


class AzureAIInterface:
    """Wraps the Azure AI client and holds the model configuration and default settings."""

    def __init__(self, api_key=None, endpoint=None, model_name=None, api_version=None):
        # Configuration - can be updated via Streamlit sidebar
        # Use the passed-in value if given, otherwise fall back to the environment variable
        self.api_key = api_key or os.getenv("api_key")
        self.endpoint = endpoint or os.getenv("endpoint")
        self.model_name = model_name or "gpt-5.4-mini"  # Default model name
        self.api_version = api_version or ""  # Empty means "use the default version"

        # Default system message - customizable in UI
        self.default_system_message = ""

        # Default model parameters - customizable in UI
        self.temperature = 0.8  # Randomness of the output
        self.top_p = 0.1  # Nucleus sampling threshold

        # Initialize client if credentials are available
        self.client = None
        if self.api_key and self.endpoint:
            try:
                self.client = self._create_client()
            except Exception as e:
                # Show the problem in the UI instead of crashing
                st.error(f"Failed to initialize Azure AI client: {str(e)}")

    def _create_client(self):
        """Build a ChatCompletionsClient appropriate for the configured endpoint."""
        # OpenAI-style v1 endpoints don't use api-version, so strip it from requests
        if "/openai/v1" in self.endpoint:
            return ChatCompletionsClient(
                endpoint=self.endpoint,
                credential=AzureKeyCredential(self.api_key),
                per_call_policies=[RemoveApiVersionPolicy()]
            )
        # Standard Azure endpoints: use the given API version, or a default one
        return ChatCompletionsClient(
            endpoint=self.endpoint,
            credential=AzureKeyCredential(self.api_key),
            api_version=self.api_version or "2024-10-21"
        )

    def update_config(self, api_key, endpoint, model_name, api_version):
        """Update the configuration and reinitialize client"""
        # Store the new values
        self.api_key = api_key
        self.endpoint = endpoint
        self.model_name = model_name
        self.api_version = api_version

        # Recreate the client with the new settings (both key and endpoint are required)
        if self.api_key and self.endpoint:
            try:
                self.client = self._create_client()
                return True, "Configuration updated successfully!"
            except Exception as e:
                return False, f"Failed to update configuration: {str(e)}"
        return False, "API key and endpoint are required"
    
    def generate_response(self, user_message, system_message=None, conversation_history=None, temperature=None, top_p=None):
        """
        Generate a response from the AI model
        
        Args:
            user_message (str): The user's input message
            system_message (str, optional): Custom system message
            conversation_history (list, optional): Previous conversation messages
            temperature (float, optional): Controls randomness in the response, use lower to be more deterministic. (0-1)
            top_p (float, optional): Controls text diversity by selecting the most probable words until a set probability is reached.(0.01-1)
        
        Returns:
            dict: Response containing the AI's message and metadata
        """
        # Bail out early if the client couldn't be created (missing/invalid credentials)
        if not self.client:
            return {
                'success': False,
                'error': 'AI client not initialized. Please check your configuration.',
                'timestamp': time.time()
            }
        
        try:
            # Build messages array
            messages = []
            
            # Add system message (custom one if provided, otherwise the default)
            if system_message:
                messages.append(SystemMessage(content=system_message))
            else:
                messages.append(SystemMessage(content=self.default_system_message))
            
            # Add conversation history if provided
            if conversation_history:
                for msg in conversation_history:
                    # Skip error entries: they are shown in the UI but are not real model replies
                    if msg.get('is_error'):
                        continue
                    if msg['role'] == 'user':
                        messages.append(UserMessage(content=msg['content']))
                    elif msg['role'] == 'assistant':
                        # Previous model replies are sent back as AssistantMessage so the
                        # model can tell them apart from system instructions
                        messages.append(AssistantMessage(content=msg['content']))
            
            # Add current user message
            messages.append(UserMessage(content=user_message))
            
            # Build completion parameters - only include provided parameters
            completion_params = {
                'messages': messages,
                'model': self.model_name
            }
            
            # Add parameters only if they are provided (not None)
            if temperature is not None:
                completion_params['temperature'] = temperature
            if top_p is not None:
                completion_params['top_p'] = top_p
            
            # Validation: temperature cannot be 0 and top_p be 0.01 at the same time
            if (temperature is not None and top_p is not None and 
                temperature == 0 and top_p == 0.01):
                completion_params['top_p'] = 1  # Adjust top_p to avoid the conflict
            
            # Get response from model (unpack the dict into keyword arguments)
            response = self.client.complete(**completion_params)
            
            # Return the first choice's text plus some metadata
            return {
                'success': True,
                'message': response.choices[0].message.content,
                'model': self.model_name,
                'timestamp': time.time()
            }
            
        except HttpResponseError as e:
            # The service returned an HTTP error (bad key, wrong endpoint, rate limit, ...)
            return {
                'success': False,
                'error': f"HTTP Error: {str(e)}",
                'timestamp': time.time()
            }
        except Exception as e:
            # Catch-all for any other unexpected error
            return {
                'success': False,
                'error': f"Error: {str(e)}",
                'timestamp': time.time()
            }

def initialize_session_state():
    """Initialize Streamlit session state variables"""
    # Streamlit reruns the whole script on every interaction, so values that must
    # persist between reruns are stored in st.session_state.

    # List of {'role', 'content'} dicts making up the chat
    if 'conversation_history' not in st.session_state:
        st.session_state.conversation_history = []
    
    # Single AzureAIInterface instance reused across reruns
    if 'ai_interface' not in st.session_state:
        st.session_state.ai_interface = AzureAIInterface()
    
    # The system message currently shown/edited in the sidebar
    if 'system_message' not in st.session_state:
        st.session_state.system_message = st.session_state.ai_interface.default_system_message
    
    # Initialize model parameters in session state
    if 'model_temperature' not in st.session_state:
        st.session_state.model_temperature = st.session_state.ai_interface.temperature
    if 'model_top_p' not in st.session_state:
        st.session_state.model_top_p = st.session_state.ai_interface.top_p
    
    # Initialize parameter visibility toggles (all hidden by default)
    # A parameter is only sent to the model when its toggle is on
    if 'show_temperature' not in st.session_state:
        st.session_state.show_temperature = False
    if 'show_top_p' not in st.session_state:
        st.session_state.show_top_p = False
    
    # Initialize system message height (pixels of the sidebar text area)
    if 'system_message_height' not in st.session_state:
        st.session_state.system_message_height = 100
    
    # Initialize reset counter for forcing slider updates
    # (changing a widget's key makes Streamlit recreate it with fresh default values)
    if 'reset_counter' not in st.session_state:
        st.session_state.reset_counter = 0

def render_sidebar():
    """Render the configuration sidebar"""
    st.sidebar.header("🔧 Configuration")
    
    # Model Configuration
    st.sidebar.subheader("Model Settings")
    
    # Text inputs pre-filled with the current configuration
    api_key = st.sidebar.text_input(
        "API Key", 
        value=st.session_state.ai_interface.api_key or "",
        type="password",  # Hide the key while typing
        help="Your Azure AI API key"
    )
    
    endpoint = st.sidebar.text_input(
        "Endpoint", 
        value=st.session_state.ai_interface.endpoint or "",
        help="Your Azure AI endpoint URL"
    )
    
    model_name = st.sidebar.text_input(
        "Model Name", 
        value=st.session_state.ai_interface.model_name,
        help="The name of the AI model to use"
    )
    
    api_version = st.sidebar.text_input(
        "API Version", 
        value=st.session_state.ai_interface.api_version,
        help="Azure AI API version"
    )
    
    # Update configuration button
    # Applies the values above to the AI interface and rebuilds the client
    if st.sidebar.button("Update Configuration"):
        success, message = st.session_state.ai_interface.update_config(
            api_key, endpoint, model_name, api_version
        )
        if success:
            st.sidebar.success(message)
        else:
            st.sidebar.error(message)
    
    # System Message Configuration
    st.sidebar.subheader("System Message")
    system_message = st.sidebar.text_area(
        "System Message",
        value=st.session_state.system_message,
        height=st.session_state.system_message_height,
        help="Define the AI's behavior and personality",
        key="system_message_textarea"
    )
    
    # Save any edits so they're used for the next request
    if system_message != st.session_state.system_message:
        st.session_state.system_message = system_message
    
    # Model Parameters Configuration with expandable section
    with st.sidebar.expander("Model Parameters", expanded=False):
        # Initialize session state for model parameters if not exists
        # (defensive duplicate of initialize_session_state)
        if 'model_temperature' not in st.session_state:
            st.session_state.model_temperature = st.session_state.ai_interface.temperature
        if 'model_top_p' not in st.session_state:
            st.session_state.model_top_p = st.session_state.ai_interface.top_p
        
        # Parameter visibility toggles
        st.markdown("**Parameter Selection:**")
        
        # Checking a box both shows the slider and enables sending that parameter
        show_temperature = st.checkbox(
            "Temperature",
            value=st.session_state.show_temperature,
            help="Show/hide Temperature parameter"
        )
        
        show_top_p = st.checkbox(
            "Top P",
            value=st.session_state.show_top_p,
            help="Show/hide Top P parameter"
        )
        
        # Update session state for visibility toggles
        st.session_state.show_temperature = show_temperature
        st.session_state.show_top_p = show_top_p
        
        st.markdown("---")  # Horizontal divider
        
        # Initialize parameter values (used if a slider is hidden)
        temperature = st.session_state.model_temperature
        top_p = st.session_state.model_top_p
        
        # Temperature slider (only show if enabled)
        if show_temperature:
            temperature = st.slider(
                "Temperature",
                min_value=0.0,
                max_value=1.0,
                value=st.session_state.model_temperature,
                step=0.01,
                help="Controls randomness: 0 = deterministic, 1 = very random",
                key=f"temperature_slider_{st.session_state.reset_counter}"  # Key changes on reset
            )
        
        # Top-p slider (only show if enabled)
        if show_top_p:
            top_p = st.slider(
                "Top P",
                min_value=0.01,
                max_value=1.0,
                value=st.session_state.model_top_p,
                step=0.01,
                help="Controls text diversity by selecting the most probable words until a set probability is reached: lower = more focused",
                key=f"top_p_slider_{st.session_state.reset_counter}"  # Key changes on reset
            )
        
        # Validation warning (only show if both parameters are visible and problematic)
        if show_temperature and show_top_p and temperature == 0.0 and top_p == 0.01:
            st.warning("⚠️ Temperature cannot be 0 and Top-p be 0.01 simultaneously. Top P will be adjusted to 1 when temperature is set to 0 (also known as greedy sampling).")
        
        # Update session state with new values (only if sliders are visible)
        if show_temperature:
            st.session_state.model_temperature = temperature
            st.session_state.ai_interface.temperature = temperature
        if show_top_p:
            st.session_state.model_top_p = top_p
            st.session_state.ai_interface.top_p = top_p
        
        # Reset parameters button
        if st.button("🔄 Reset Parameters to Default"):
            # Reset only visible/enabled parameters to defaults
            reset_params = []
            
            if st.session_state.show_temperature:
                st.session_state.model_temperature = 0.8
                st.session_state.ai_interface.temperature = 0.8
                reset_params.append("Temperature")
            
            if st.session_state.show_top_p:
                st.session_state.model_top_p = 0.1
                st.session_state.ai_interface.top_p = 0.1
                reset_params.append("Top P")
            
            if reset_params:
                # Increment counter to force slider re-render with new keys
                st.session_state.reset_counter += 1
            
            st.rerun()  # Rerun the script immediately so the sliders show the defaults
    
    # Chat Controls
    st.sidebar.subheader("Chat Controls")
    
    # Wipe the conversation and refresh the page
    if st.sidebar.button("🗑️ Clear Chat History"):
        st.session_state.conversation_history = []
        st.rerun()
    
    # Export conversation
    # The export button only appears when there is something to export
    if st.session_state.conversation_history:
        if st.sidebar.button("📥 Export Conversation"):
            export_conversation()

def export_conversation():
    """Export conversation history as a downloadable file"""
    # Guard against exporting an empty chat
    if not st.session_state.conversation_history:
        st.sidebar.warning("No conversation to export")
        return
    
    # Create export content (Markdown text: header with metadata, then each message)
    export_content = f"# Conversation Export\n"
    export_content += f"**Date:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
    export_content += f"**Model:** {st.session_state.ai_interface.model_name}\n"
    export_content += f"**System Message:** {st.session_state.system_message}\n\n"
    export_content += "---\n\n"
    
    # Number the messages starting at 1 and label each by role
    # Error entries are left out of the export
    exportable = [m for m in st.session_state.conversation_history if not m.get('is_error')]
    for i, msg in enumerate(exportable, 1):
        role = "**User**" if msg['role'] == 'user' else "**Assistant**"
        export_content += f"## Message {i} - {role}\n\n{msg['content']}\n\n"
    
    # Create download button
    # The file name includes a timestamp so exports don't overwrite each other
    st.sidebar.download_button(
        label="Download Conversation",
        data=export_content,
        file_name=f"conversation_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md",
        mime="text/markdown"
    )

def render_chat_interface():
    """Render the main chat interface"""
    st.header("🤖 Text Generation App Interface")
    st.subheader("Powered by Azure AI Foundry")
    
    # Display conversation history
    chat_container = st.container()  # Holds the previously exchanged messages
    
    with chat_container:
        if not st.session_state.conversation_history:
            # Empty chat: show a welcome hint
            st.info("👋 Welcome! Type a message below to start the conversation.")
        else:
            # Replay every stored message as a chat bubble
            for msg in st.session_state.conversation_history:
                if msg['role'] == 'user':
                    with st.chat_message("user", avatar="🙋"):
                        st.write(msg['content'])
                else:
                    with st.chat_message("assistant", avatar="🤖"):
                        if msg.get('is_error'):
                            st.error(msg['content'])  # Re-display stored errors as errors
                        else:
                            st.write(msg['content'])
    
    # Chat input
    # Returns the typed text when the user presses Enter, otherwise None
    user_input = st.chat_input("Type your message here...")
    
    if user_input:
        # Add user message to history
        st.session_state.conversation_history.append({
            'role': 'user',
            'content': user_input
        })
        
        # Display user message immediately
        with st.chat_message("user", avatar="🙋"):
            st.write(user_input)
        
        # Generate AI response
        with st.chat_message("assistant", avatar="🤖"):
            with st.spinner("Thinking..."):  # Spinner shown while waiting for the model
                # Only pass parameters that are enabled (visible)
                kwargs = {
                    'user_message': user_input,
                    'system_message': st.session_state.system_message,
                    'conversation_history': st.session_state.conversation_history[:-1]  # Exclude current user message
                }
                
                # Add parameters only if they are enabled
                if st.session_state.show_temperature:
                    kwargs['temperature'] = st.session_state.model_temperature
                if st.session_state.show_top_p:
                    kwargs['top_p'] = st.session_state.model_top_p
                
                # Call the model with the collected arguments
                response = st.session_state.ai_interface.generate_response(**kwargs)
            
            if response['success']:
                # Show the reply
                st.write(response['message'])
                # Add AI response to history
                st.session_state.conversation_history.append({
                    'role': 'assistant',
                    'content': response['message']
                })
            else:
                # Show the error in red
                error_msg = f"❌ Error: {response['error']}"
                st.error(error_msg)
                # Add error to history, flagged so it stays visible in the UI
                # but is never sent back to the model on later requests
                st.session_state.conversation_history.append({
                    'role': 'assistant',
                    'content': error_msg,
                    'is_error': True
                })

def main():
    """Main Streamlit application"""
    # Must be the first Streamlit command: sets the tab title, icon and layout
    st.set_page_config(
        page_title="Text Generation App - Streamlit Interface",
        page_icon="🤖",
        layout="wide",  # Use the full browser width
        initial_sidebar_state="expanded"  # Sidebar open on load
    )
    
    # Custom CSS for better styling
    st.markdown("""
    <style>
    /* Add space above the main content */
    .main > div {
        padding-top: 2rem;
    }
    
    /* Space between chat bubbles */
    .stChatMessage {
        margin-bottom: 1rem;
    }
    
    /* Center the loading spinner text */
    .stSpinner {
        text-align: center;
    }
    
    /* Gradient background for the sidebar */
    .sidebar .sidebar-content {
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
    }
    
    /* Make buttons fill the available width */
    .stButton > button {
        width: 100%;
    }
    
    /* Rounded corners for text inputs and text areas */
    .stTextInput > div > div > input {
        border-radius: 10px;
    }
    
    .stTextArea > div > div > textarea {
        border-radius: 10px;
    }
    </style>
    """, unsafe_allow_html=True)  # unsafe_allow_html lets the <style> tag through
    
    # Initialize session state
    initialize_session_state()
    
    # Render sidebar
    render_sidebar()
    
    # Render main chat interface
    render_chat_interface()
    
    # Footer
    st.markdown("---")
    st.markdown(
        "💡 **Tip:** Use the configuration tab to adjust your AI model settings and customize the system message. "
        "You can export your conversation history at any time!"
    )

# Run the app only when this file is executed directly (e.g. `streamlit run user_interface.py`)
if __name__ == "__main__":
    main()
