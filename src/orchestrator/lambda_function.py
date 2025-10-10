import json
import boto3
import os
import urllib.parse

# Initialize AWS clients
s3_client = boto3.client('s3')
bedrock_agent_runtime_client = boto3.client('bedrock-agent-runtime')

# Get agent details and bucket name from environment variables
REPO_SCANNER_AGENT_ID = os.environ.get("REPO_SCANNER_AGENT_ID")
REPO_SCANNER_AGENT_ALIAS_ID = os.environ.get("REPO_SCANNER_AGENT_ALIAS_ID")
PROJECT_SUMMARIZER_AGENT_ID = os.environ.get("PROJECT_SUMMARIZER_AGENT_ID")
PROJECT_SUMMARIZER_AGENT_ALIAS_ID = os.environ.get(
    "PROJECT_SUMMARIZER_AGENT_ALIAS_ID")
INSTALLATION_GUIDE_AGENT_ID = os.environ.get("INSTALLATION_GUIDE_AGENT_ID")
INSTALLATION_GUIDE_AGENT_ALIAS_ID = os.environ.get(
    "INSTALLATION_GUIDE_AGENT_ALIAS_ID")
USAGE_EXAMPLES_AGENT_ID = os.environ.get("USAGE_EXAMPLES_AGENT_ID")
USAGE_EXAMPLES_AGENT_ALIAS_ID = os.environ.get("USAGE_EXAMPLES_AGENT_ALIAS_ID")
FINAL_COMPILER_AGENT_ID = os.environ.get("FINAL_COMPILER_AGENT_ID")
FINAL_COMPILER_AGENT_ALIAS_ID = os.environ.get("FINAL_COMPILER_AGENT_ALIAS_ID")
OUTPUT_BUCKET = os.environ.get("OUTPUT_BUCKET")


def invoke_agent_helper(agent_id, alias_id, session_id, input_text):
    """A helper function to invoke a Bedrock agent and get the final response."""
    print(f"Invoking agent {agent_id}...")
    try:
        response = bedrock_agent_runtime_client.invoke_agent(
            agentId=agent_id,
            agentAliasId=alias_id,
            sessionId=session_id,
            inputText=input_text
        )

        completion = ""
        for event in response.get("completion"):
            chunk = event["chunk"]
            completion += chunk["bytes"].decode()

        print(f"Agent {agent_id} returned successfully.")
        return completion
    except Exception as e:
        print(f"Error invoking agent {agent_id}: {e}")
        return f"Error processing this section: {e}"


def handler(event, context):
    """The main Lambda handler function."""
    print("Orchestrator started.")

    # 1. Get the S3 object key and decode it to get the original repo URL
    key = event['Records'][0]['s3']['object']['key']
    filename = key.replace('inputs/', '')
    repo_url = urllib.parse.unquote_plus(filename)

    # 2. Define variables for the workflow
    session_id = context.aws_request_id
    sanitized_repo_name = repo_url.split('/')[-1].replace('.git', '')
    output_key = f"outputs/{sanitized_repo_name}/README.md"

    print(f"Processing repository: {repo_url}")

    # 3. Call the analytical agents in sequence
    file_list_json = invoke_agent_helper(
        REPO_SCANNER_AGENT_ID, REPO_SCANNER_AGENT_ALIAS_ID, session_id, repo_url
    )
    project_summary = invoke_agent_helper(
        PROJECT_SUMMARIZER_AGENT_ID, PROJECT_SUMMARIZER_AGENT_ALIAS_ID, session_id, file_list_json
    )
    installation_guide = invoke_agent_helper(
        INSTALLATION_GUIDE_AGENT_ID, INSTALLATION_GUIDE_AGENT_ALIAS_ID, session_id, file_list_json
    )
    usage_examples = invoke_agent_helper(
        USAGE_EXAMPLES_AGENT_ID, USAGE_EXAMPLES_AGENT_ALIAS_ID, session_id, file_list_json
    )

    # 4. Assemble the inputs for the final compiler agent
    compiler_input = {
        "repository_name": sanitized_repo_name,
        "project_summary": project_summary,
        "installation_guide": installation_guide,
        "usage_examples": usage_examples
    }
    compiler_input_json = json.dumps(compiler_input)

    # 5. Call the compiler agent to get the raw Markdown output
    raw_output = invoke_agent_helper(
        FINAL_COMPILER_AGENT_ID, FINAL_COMPILER_AGENT_ALIAS_ID, session_id, compiler_input_json
    )

    # 6. Clean the agent's output to remove any preamble before the first headline
    # This is the corrected, robust cleanup logic.
    readme_content = raw_output  # Set a safe default
    try:
        # Find the first H1 header ('# ') and take everything from that point onward
        start_index = raw_output.index('# ')
        readme_content = raw_output[start_index:]
        print("Successfully removed preamble from agent output.")
    except ValueError:
        # This will run if the agent behaves and doesn't include a preamble with a space
        print("No preamble found, using raw output.")

    # 7. Upload the final, cleaned README.md to the output S3 bucket
    try:
        s3_client.put_object(
            Bucket=OUTPUT_BUCKET,
            Key=output_key,
            Body=readme_content,
            ContentType='text/markdown'
        )
        print(
            f"Successfully uploaded README.md to s3://{OUTPUT_BUCKET}/{output_key}")
    except Exception as e:
        print(f"Error uploading README.md to S3: {e}")
        raise e

    return {
        'statusCode': 200,
        'body': json.dumps('README.md generated successfully!')
    }
