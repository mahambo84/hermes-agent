#!/usr/bin/env python3
"""
Honcho v3 + LMStudio Setup Verification Script

Проверка корректной конфигурации Honcho v3 с локальными эмбеддингами через LMStudio.

Usage: ./verify_honcho_lmstudio.py
"""

import subprocess
import json
import sys
import time

def run_cmd(cmd, timeout=30):
    """Execute command and return output."""
    try:
        result = subprocess.run(
            cmd, 
            shell=True, 
            capture_output=True, 
            text=True, 
            timeout=timeout
        )
        return result.returncode == 0, result.stdout.strip(), result.stderr.strip()
    except subprocess.TimeoutExpired:
        return False, "", "Command timed out"
    except Exception as e:
        return False, "", str(e)

def check_lmsudio_models():
    """Check if LMStudio is accessible and has embedding models."""
    print("🔍 Checking LMStudio availability...")
    
    success, stdout, stderr = run_cmd(
        "curl -s http://192.168.2.107:1234/v1/models | python3 -m json.tool"
    )
    
    if not success:
        print(f"❌ LMStudio models check failed")
        return False
    
    if "text-embedding-mxbai-embed-large-v1" in stdout:
        print("✅ LMStudio has text-embedding-mxbai-embed-large-v1")
        return True
    else:
        print(f"⚠️  Embedding model not found. Available models:\n{stdout[:500]}")
        return False

def test_embeddings_directly():
    """Test embedding generation directly via LMStudio."""
    print("\n🔍 Testing embeddings directly...")
    
    success, stdout, stderr = run_cmd(
        "curl -s http://192.168.2.107:1234/v1/embeddings "
        "-H 'Content-Type: application/json' "
        "-d '{\"model\": \"text-embedding-mxbai-embed-large-v1\", \"input\": \"test\"}' "
        "| python3 -c \"import sys,json; d=json.load(sys.stdin); print('OK' if len(d.get('data',[]))>0 and len(d['data'][0].get('embedding',[]))==1024 else 'FAIL')\""
    )
    
    if success and "OK" in stdout:
        print("✅ Embeddings working (1024 dimensions)")
        return True
    else:
        print(f"❌ Embeddings test failed: {stdout} | {stderr}")
        return False

def check_honcho_health():
    """Check Honcho API health."""
    print("\n🔍 Checking Honcho health...")
    
    success, stdout, stderr = run_cmd(
        "curl -s http://localhost:8000/health | python3 -m json.tool"
    )
    
    if success and "ok" in stdout.lower():
        print("✅ Honcho API is healthy")
        return True
    else:
        print(f"❌ Honcho health check failed: {stdout} | {stderr}")
        return False

def check_env_config():
    """Check .env configuration inside container."""
    print("\n🔍 Checking .env configuration...")
    
    success, stdout, stderr = run_cmd(
        "docker exec honcho-api-1 env | grep -i embed"
    )
    
    required_vars = [
        "LLM_EMBEDDING_BASE_URL=http://192.168.2.107:1234/v1",
        "LLM_EMBEDDING_MODEL=text-embedding-mxbai-embed-large-v1",
        "LLM_EMBEDDING_API_KEY="
    ]
    
    all_present = True
    for var in required_vars:
        if var in stdout:
            print(f"✅ {var[:50]}")
        else:
            print(f"❌ Missing: {var[:50]}")
            all_present = False
    
    return all_present

def test_conclusion_creation():
    """Test creating a conclusion via API."""
    print("\n🔍 Testing conclusion creation...")
    
    peer_id = "607040221"
    workspace_id = "hermes"
    
    payload = {
        "conclusions": [{
            "content": f"Verification test at {time.strftime('%Y-%m-%d %H:%M')}",
            "observer_id": peer_id,
            "observed_id": peer_id,
            "session_id": None
        }]
    }
    
    success, stdout, stderr = run_cmd(
        f"curl -s -X POST http://localhost:8000/v3/workspaces/{workspace_id}/conclusions "
        "-H 'Content-Type: application/json' "
        f"-d '{json.dumps(payload)}'"
    )
    
    if success and "201" in stdout or "created" in stdout.lower():
        print("✅ Conclusion creation successful")
        return True
    else:
        print(f"❌ Conclusion creation failed: {stdout} | {stderr}")
        return False

def main():
    """Run all verification checks."""
    print("=" * 60)
    print("Honcho v3 + LMStudio Setup Verification")
    print("=" * 60)
    
    results = []
    
    results.append(("LMStudio models", check_lmsudio_models()))
    results.append(("Direct embeddings test", test_embeddings_directly()))
    results.append(("Honcho health", check_honcho_health()))
    results.append((".env config", check_env_config()))
    results.append(("Conclusion creation", test_conclusion_creation()))
    
    print("\n" + "=" * 60)
    print("Summary")
    print("=" * 60)
    
    passed = sum(1 for _, result in results if result)
    total = len(results)
    
    for name, result in results:
        status = "✅ PASS" if result else "❌ FAIL"
        print(f"{status}: {name}")
    
    print(f"\nTotal: {passed}/{total} checks passed")
    
    if passed == total:
        print("\n🎉 All checks passed! Honcho + LMStudio setup is ready.")
        return 0
    else:
        print(f"\n⚠️  {total - passed} check(s) failed. Review the output above.")
        return 1

if __name__ == "__main__":
    sys.exit(main())