"""Engine configuration and real subprocess adapter integration tests."""
import copy
import json
from pathlib import Path
import tempfile
import sys
import time
import unittest
from unittest.mock import patch
from engine_registry import EngineRegistry,ConfigConflict,verify_snapshot
from test_workflow_api import WorkflowApiTests
import server

class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.registry=EngineRegistry(server.ROOT,self.temp.name)
    def tearDown(self):self.temp.cleanup()

    def test_conflicting_settings_and_disabled_default_rejected(self):
        config=self.registry.load();old=copy.deepcopy(config)
        config['defaults']['tts']='qwen-fast';saved=self.registry.save(config,0)
        with self.assertRaises(ConfigConflict):self.registry.save(old,0)
        saved['engines'][1]['enabled']=False
        with self.assertRaises(ValueError):self.registry.save(saved,1)

    def test_restore_keeps_new_ids_disabled_and_creates_new_revision(self):
        config=self.registry.load();entry=copy.deepcopy(config['engines'][1]);entry.update(id='additional-engine',name='Additional')
        config['engines'].append(entry);config['defaults']['tts']=entry['id']
        self.registry.save(config,0)
        restored=self.registry.restore(0,1)
        self.assertEqual(restored['revision'],2)
        self.assertEqual(restored['defaults']['tts'],'qwen-news')
        self.assertFalse(next(e for e in restored['engines'] if e['id']==entry['id'])['enabled'])

    def test_snapshot_detects_adapter_file_replacement(self):
        script=Path(self.temp.name)/'adapter.py';script.write_text('print(1)')
        entry=copy.deepcopy(self.registry.load()['engines'][0]);entry['script']=str(script)
        snapshot=self.registry.snapshot(entry);script.write_text('print(2)')
        with self.assertRaises(ValueError):verify_snapshot(snapshot)

    def test_invalid_driver_and_shell_string_rejected(self):
        config=self.registry.load();config['engines'][0]['driver']='shell'
        with self.assertRaises(ValueError):self.registry.save(config,0)
        config=self.registry.load();config['engines'][0]['python']='python -c something'
        with self.assertRaises(ValueError):self.registry.save(config,0)

class MaintenanceApiTests(WorkflowApiTests):
    def setUp(self):self.initial=server.engines().load()
    def tearDown(self):
        current=server.engines().load()
        if current['revision']!=self.initial['revision']:server.engines().restore(self.initial['revision'],current['revision'])

    def test_default_change_only_affects_new_projects_and_cas(self):
        _,before=self.post('/api/projects/new',{'title':'before'})
        config=server.engines().load();config['defaults']['tts']='qwen-fast'
        status,data=self.post('/api/maintenance/save',{'config':config,'revision':config['revision']})
        self.assertEqual(status,200)
        self.assertEqual(self.post('/api/maintenance/save',{'config':config,'revision':config['revision']})[0],409)
        _,after=self.post('/api/projects/new',{'title':'after'})
        self.assertEqual(after['tts_engine'],'qwen-fast')
        self.assertEqual(server.get('projects',before['id'])['tts_engine'],'qwen-news')

    def test_job_keeps_queued_configuration_snapshot(self):
        _,project=self.post('/api/projects/new',{'title':'snapshot'})
        project['scenes'][0]['speech']='테스트';_,project=self.post('/api/projects/save',project)
        _,job=self.post('/api/tts',{'id':project['id']})
        config=server.engines().load();config['engines'][0]['python']=str(Path(self.directory.name)/'different-python.exe')
        self.assertEqual(self.post('/api/maintenance/save',{'config':config,'revision':config['revision']})[0],200)
        stored=server.get('jobs',job['id'])
        self.assertNotEqual(stored['engine_snapshot']['python'],config['engines'][0]['python'])
        self.assertIn('script_sha256',stored['engine_snapshot'])

    def test_python_tts_adapter_roundtrip_and_invalid_report_rejected(self):
        script=Path(self.directory.name)/'fixture_tts.py'
        script.write_text('''import json,sys,wave,struct,math
from pathlib import Path
r=json.loads(Path(sys.argv[1]).read_text(encoding='utf-8')); results=[]
for item in r['items']:
    with wave.open(item['output'],'wb') as w:
        w.setparams((1,2,24000,0,'NONE','not compressed'))
        w.writeframes(b''.join(struct.pack('<h',int(1000*math.sin(i/12))) for i in range(12000)))
    results.append(dict(item,duration=.5,chunks=[]))
Path(r['report']).write_text(json.dumps(dict(results=results)),encoding='utf-8')
''',encoding='utf-8')
        config=server.engines().load();entry=copy.deepcopy(config['engines'][0])
        entry.update(id='fixture-tts',name='Test fixture only',python=sys.executable,
                     script=str(script),model='fixture-model',instruct='')
        config['engines'].append(entry);server.engines().save(config,config['revision'])
        project=server.create_project({'title':'fixture'})
        project.update(tts_engine=entry['id'],tts_model=entry['model'],tts_instruct='')
        project['scenes'][0]['speech']='어댑터 계약 테스트';server.put('projects',project)
        job=dict(id='fixture-job',project_id=project['id'],artifacts=[],message='',
                 engine_snapshot=server.engines().snapshot(entry),support_ffmpeg=server.runtime_ffmpeg())
        folder=server.DATA/'outputs/fixture-job';folder.mkdir(parents=True)
        server.tts_job(job,project,folder)
        self.assertEqual(job['status'],'done')
        saved=server.get('projects',project['id'])['scenes'][0]
        self.assertTrue((server.DATA/saved['audio']).is_file())
        self.assertEqual(saved['tts_metadata']['adapter_id'],'fixture-tts')
        request=json.loads((folder/'tts-request.json').read_text(encoding='utf-8'))
        with self.assertRaises(ValueError):
            server.validate_tts_report(request,{'results':[]},job['engine_snapshot'])

    def test_external_video_adapter_creates_real_mp4(self):
        config=server.engines().load();entry=server.engines().get('ffmpeg',config=config)
        entry.update(id='fixture-video',name='External video test',driver='python',
            python=sys.executable,script=str(server.ROOT/'adapters/video_adapter_example.py'))
        config['engines'].append(entry);server.engines().save(config,config['revision'])
        project=server.create_project({'title':'external video'})
        project['video_engine']=entry['id']
        job=dict(id='external-video-job',project_id=None,artifacts=[],message='',
                 engine_snapshot=server.engines().snapshot(entry),support_ffmpeg=server.runtime_ffmpeg())
        folder=server.DATA/'outputs/external-video-job';folder.mkdir(parents=True)
        server.maintenance_test_job(job,project,folder)
        self.assertEqual(job['status'],'done')
        self.assertTrue((folder/'final.mp4').is_file())
        self.assertTrue((folder/'production-bundle.zip').is_file())
        project['presentation']='standard'
        with self.assertRaises(ValueError):
            server.check_video_outputs(project,json.loads((folder/'timeline.json').read_text()),folder,server.runtime_ffmpeg())

if __name__=='__main__':unittest.main()
