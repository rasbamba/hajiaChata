import os,tempfile,unittest
from fastapi.testclient import TestClient
TEMP=tempfile.TemporaryDirectory();os.environ['DATA_DIR']=TEMP.name;os.environ['INVITE_CODE']='test-family-code';os.environ['SECURE_COOKIE']='0';os.environ['APP_ORIGIN']='http://testserver'
from main import app
class ChatTest(unittest.TestCase):
 def test_flow(self):
  a,b,c=[TestClient(app) for _ in range(3)]
  for client,name in zip((a,b,c),('alice','bob','charlie')):
   r=client.post('/api/register',json={'username':name,'password':'long-password123','name':name.title(),'invite':'test-family-code'});self.assertEqual(r.status_code,200)
  aid=a.get('/api/me').json()['id'];bid=b.get('/api/me').json()['id'];self.assertEqual(a.post(f'/api/messages/{bid}',json={'body':'no'}).status_code,403)
  self.assertEqual(a.post('/api/contacts',json={'username':'bob'}).status_code,200);self.assertEqual(b.post(f'/api/contacts/{aid}/accept').status_code,200)
  r=a.post(f'/api/messages/{bid}',json={'body':'Hello family'});self.assertEqual(r.status_code,200)
  r=a.post('/api/upload',files={'file':('voice.webm',b'test bytes','audio/webm')});self.assertEqual(r.status_code,200);mid=r.json()['id'];self.assertEqual(b.get('/api/media/'+mid).status_code,403)
  self.assertEqual(a.post(f'/api/messages/{bid}',json={'kind':'audio','media_id':mid}).status_code,200);self.assertEqual(b.get('/api/media/'+mid).content,b'test bytes');self.assertEqual(c.get('/api/media/'+mid).status_code,403);self.assertEqual(c.get(f'/api/messages/{bid}').status_code,403)
  pic=a.post('/api/upload',files={'file':('photo.png',b'test image','image/png')}).json()['id']
  self.assertEqual(a.put('/api/profile',json={'name':'Alice new','about':'Family','avatar_id':pic}).status_code,200)
  self.assertEqual(b.get('/api/media/'+pic).status_code,200);self.assertEqual(c.get('/api/media/'+pic).status_code,403)
  self.assertEqual(b.get('/api/contacts').json()[0]['avatar_id'],pic)
  photo=a.post('/api/upload',files={'file':('status.png',b'test status','image/png')}).json()['id']
  self.assertEqual(a.post('/api/statuses',json={'body':'Hello','media_id':photo}).status_code,200)
  statuses=b.get('/api/statuses').json();self.assertEqual(len(statuses),1);self.assertEqual(c.get('/api/statuses').json(),[])
  self.assertEqual(b.get('/api/media/'+photo).status_code,200);self.assertEqual(c.get('/api/media/'+photo).status_code,403)
  self.assertEqual(b.delete('/api/statuses/'+str(statuses[0]['id'])).status_code,404)
  self.assertEqual(a.delete('/api/statuses/'+str(statuses[0]['id'])).status_code,200);self.assertEqual(b.get('/api/media/'+photo).status_code,403)
  self.assertEqual(len(b.get(f'/api/messages/{aid}').json()),2);a.post('/api/logout');self.assertEqual(a.get('/api/me').status_code,401);self.assertEqual(a.post('/api/login',json={'username':'alice','password':'long-password123'}).status_code,200)
  self.assertEqual(a.post('/api/contacts',headers={'origin':'https://evil.example'},json={'username':'charlie'}).status_code,403)
if __name__=='__main__':unittest.main()
