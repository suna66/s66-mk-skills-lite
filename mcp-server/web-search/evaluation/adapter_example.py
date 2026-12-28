import json,sys
# Replace search() with your web_search_mcp.py implementation.
def search(query,top_k):
    raise NotImplementedError('Connect your MCP search function here')
if __name__=='__main__':
    request=json.load(sys.stdin)
    print(json.dumps({'results':search(request['query'],request.get('top_k',5))},ensure_ascii=False))
