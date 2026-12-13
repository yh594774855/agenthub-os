import argparse, json, os, subprocess, tempfile, unittest
from pathlib import Path
from unittest.mock import patch, MagicMock
import hub, worker

ASOF='2026-12-12T00:00:00+00:00'
FREE={'plan':'free','hasPendingUpdate':False,'paymentHealth':{'hasDefaultPaymentMethod':False}}

class FakeDisk:
    """Local substitute for documented SDK methods. Never contacts Archil."""
    def __init__(self, root): self.root=Path(root); self.calls=[]
    def object_exists(self,key): return (self.root/key).exists()
    def put_object(self,key,data):
        p=self.root/key;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
    def get_object(self,key): return (self.root/key).read_bytes()
    def exec(self,cmd,**opts):
        self.calls.append((cmd,opts))
        result=subprocess.run(cmd,shell=True,cwd=self.root,timeout=opts['timeout_seconds'],capture_output=True)
        proc=MagicMock();proc.wait.return_value.exit_code=result.returncode;return proc

class HubTests(unittest.TestCase):
    def args(self,root,**kw):
        a=dict(input=str(hub.HERE/'sample.txt'),output=str(root),archil=False,mock=True,llm=False,as_of=ASOF,disk_name='agenthub-test',timeout=10);a.update(kw);return argparse.Namespace(**a)
    def test_mock_commands_cache_persistence_and_dashboard(self):
        with tempfile.TemporaryDirectory() as d:
            out=hub.run(self.args(d)); ex=worker.read(out/'extracted.json'); self.assertEqual(len(ex['items']),3)
            review=worker.read(out/'review.json');self.assertIn('Expired',review['decisions'][1]['flags']);self.assertIn('Deadline unknown',review['decisions'][2]['flags'])
            self.assertNotEqual(ex['pid'],review['pid']);self.assertTrue((out/'report.md').exists()); self.assertIn('local / mock',(out/'dashboard.html').read_text())
            self.assertEqual(hub.main(['status',str(out)]),0);stamp=(out/'extracted.json').stat().st_mtime_ns
            same=hub.run(self.args(d));self.assertEqual(out,same);self.assertEqual(stamp,(out/'extracted.json').stat().st_mtime_ns);self.assertTrue(all(e['status']=='cache hit' for e in worker.read(out/'status.json')['events']))
    def test_rules_actual_input(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'in.txt';p.write_text('New event | credits | unknown | no known restrictions | https://example.org')
            out=hub.run(self.args(d,input=str(p),mock=False));self.assertEqual(worker.read(out/'extracted.json')['items'][0]['name'],'New event')
    def test_fake_archil_two_execs_and_reuse(self):
        with tempfile.TemporaryDirectory() as d,tempfile.TemporaryDirectory() as r:
            disk=FakeDisk(d)
            with patch('hub.archil_connection',return_value=disk):
                out=hub.run(self.args(r,mock=False,archil=True));self.assertEqual(len(disk.calls),2)
                self.assertTrue(all(c[1]['stream'] and c[1]['base_image']=='python:3.11' for c in disk.calls))
                self.assertEqual(worker.read(out/'status.json')['backend'],'archil')
                self.assertEqual(hub.run(self.args(r,mock=False,archil=True)),out);self.assertEqual(len(disk.calls),2)
    def test_timeout(self):
        with self.assertRaisesRegex(RuntimeError,'timeout'): hub.timed([os.sys.executable,'-c','import time;time.sleep(3)'],0.05)
    def test_billing_guard(self):
        hub.free_guard(FREE)
        for bad in ({},{**FREE,'plan':'developer'},{**FREE,'hasPendingUpdate':True},{**FREE,'paymentHealth':{'hasDefaultPaymentMethod':True}}):
            with self.assertRaises(RuntimeError): hub.free_guard(bad)
    def test_missing_credentials(self):
        with patch.dict(os.environ,{},clear=True): self.assertEqual(hub.main(['check-free']),1)
    def test_check_free_command(self):
        with patch.dict(os.environ,{'ARCHIL_API_KEY':'fake-test-key'},clear=True),patch('hub.api',return_value=FREE) as api:
            self.assertEqual(hub.main(['check-free']),0);api.assert_called_once_with('/api/billing/subscription','fake-test-key')
    def test_model_gate(self):
        with patch.dict(os.environ,{},clear=True):
            with self.assertRaises(RuntimeError): hub.model_env('llm')
    def test_model_protocol_stub(self):
        response=MagicMock();response.__enter__.return_value.read.return_value=json.dumps({'choices':[{'message':{'content':'[]'}}],'usage':{'total_tokens':12}}).encode()
        opener=MagicMock();opener.open.return_value=response
        with patch.dict(os.environ,{'OPENAI_BASE_URL':'https://example.invalid/v1','OPENAI_API_KEY':'test-not-real','MODEL':'test'},clear=True),patch('worker.urllib.request.build_opener',return_value=opener):
            result,usage=worker.llm('test','sample',20);self.assertEqual(result,'[]');self.assertEqual(usage['total_tokens'],12)
            req=opener.open.call_args.args[0];self.assertEqual(req.full_url,'https://example.invalid/v1/chat/completions');self.assertEqual(json.loads(req.data)['max_tokens'],20)
    def test_bad_model_json(self):
        for bad in ('{}','[]','[{"name":"x"}]'):
            with self.assertRaises(ValueError):worker.parse_items(bad)
    def test_mock_cloud_refused(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):hub.run(self.args(d,archil=True))
    def test_failed_remote_command(self):
        disk=MagicMock();disk.exec.return_value.wait.return_value.exit_code=1
        with self.assertRaises(RuntimeError):hub.remote_exec(disk,'false',{},10)
    def test_source_change_cache_key(self):
        self.assertNotEqual(hub.digest(b'first','rules',ASOF,{}),hub.digest(b'second','rules',ASOF,{}))
if __name__=='__main__':unittest.main()
