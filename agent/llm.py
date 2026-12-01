import os
from langchain_aws import BedrockEmbeddings, ChatBedrockConverse

_region = os.environ.get("AWS_REGION", "us-east-1")
llm = ChatBedrockConverse(model="amazon.nova-lite-v1:0", region_name=_region, max_tokens=1000)
rag_llm = ChatBedrockConverse(
    model="us.anthropic.claude-haiku-4-5-20251001-v1:0", region_name=_region, max_tokens=1000
)
embedding_model = BedrockEmbeddings(model_id="amazon.titan-embed-text-v1", region_name=_region)
