"""State-changing workflow checks against an isolated DB, never the user's projects."""
import copy
import json
import queue
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from test_workflow_api import WorkflowApiTests
import server


class StudioApiTests(WorkflowApiTests):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.old_queue=server.JOBS;server.JOBS=queue.Queue()

    @classmethod
    def tearDownClass(cls):
        server.JOBS=cls.old_queue
        super().tearDownClass()

    def new(self):
        status,project=self.post('/api/projects/new',{'title':'새 뉴스','team':'테스트팀'})
        self.assertEqual(status,200)
        return project

    def test_new_qwen_defaults_and_script_roundtrip(self):
        p=self.new()
        self.assertEqual(p['tts_model'],server.QWEN_NEWS)
        self.assertEqual(p['speech_rate'],1.3)
        self.assertEqual(p['presentation'],'news')
        self.assertFalse(p['image_motion'])
        text='의심스러운 링크는 확인하세요.\n\n공식 경로에서 업데이트하세요.'
        status,p=self.post('/api/projects/script',dict(id=p['id'],version=p['version'],script=text))
        self.assertEqual(status,200)
        self.assertEqual([x['speech'] for x in p['scenes']],text.split('\n\n'))
        status,other=self.post('/api/projects/duplicate',dict(id=p['id'],version=p['version']))
        self.assertEqual(status,200)
        self.assertNotEqual(other['id'],p['id'])
        self.assertTrue(set(s['id'] for s in p['scenes']).isdisjoint(s['id'] for s in other['scenes']))
        self.assertEqual(self.post('/api/projects/script',dict(id=p['id'],version=0,script=text))[0],409)

    def test_two_simultaneous_saves_cannot_overwrite_each_other(self):
        p=self.new();a=copy.deepcopy(p);b=copy.deepcopy(p)
        a['title']='첫 번째 수정';b['title']='두 번째 수정'
        with ThreadPoolExecutor(max_workers=2) as executor:
            results=list(executor.map(lambda value:self.post('/api/projects/save',value),[a,b]))
        self.assertEqual(sorted(status for status,_ in results),[200,409])
        saved=server.get('projects',p['id'])
        self.assertEqual(saved['version'],1)
        self.assertIn(saved['title'],['첫 번째 수정','두 번째 수정'])

    def test_approval_requires_checks_and_changes_reset_review(self):
        p=self.new();p['state']='approved'
        self.assertEqual(self.post('/api/projects/save',p)[0],400)
        p['reviewer']='검수자';p['review_checks']={k:True for k in server.REVIEW_KEYS}
        status,p=self.post('/api/projects/save',p)
        self.assertEqual(status,200);self.assertEqual(p['state'],'approved')
        p['scenes'][0]['subtitle']='수정된 내용'
        status,p=self.post('/api/projects/save',p)
        self.assertEqual(status,200);self.assertEqual(p['state'],'review')
        self.assertFalse(any(p['review_checks'].values()))

    def test_archive_blocks_jobs_and_restore_keeps_data(self):
        p=self.new()
        status,p=self.post('/api/projects/archive',dict(id=p['id'],version=p['version']))
        self.assertEqual(status,200);self.assertTrue(p['archived'])
        self.assertEqual(self.post('/api/render',dict(id=p['id']))[0],400)
        status,p=self.post('/api/projects/archive',dict(id=p['id'],version=p['version'],archived=False))
        self.assertEqual(status,200);self.assertFalse(p['archived'])
        self.assertEqual(p['title'],'새 뉴스')

    def test_duplicate_submission_and_pending_cancellation(self):
        p=self.new()
        status,job=self.post('/api/render',dict(id=p['id']))
        self.assertEqual(status,200)
        self.assertEqual(self.post('/api/render',dict(id=p['id']))[0],400)
        self.assertEqual(self.post('/api/jobs/cancel',dict(id=job['id']))[0],200)
        self.assertEqual(server.get('jobs',job['id'])['status'],'cancelled')
        self.assertTrue(server.CANCEL_EVENTS[job['id']].is_set())
        self.assertEqual(self.post('/api/jobs/cancel',dict(id=job['id']))[0],400)

    def test_image_upload_rejects_wrong_file_content(self):
        status,_=self.post('/api/upload',dict(name='bad.png',base64='bm90IGFuIGltYWdl'))
        self.assertEqual(status,400)

    def test_cross_origin_write_rejected(self):
        request=urllib.request.Request(self.url+'/api/projects/new',data=b'{"title":"x"}',
            headers={'Content-Type':'application/json','Origin':'https://other.invalid'})
        with self.assertRaises(urllib.error.HTTPError) as error:self.client.open(request)
        self.assertEqual(error.exception.code,403)


if __name__=='__main__':
    import unittest
    unittest.main()
