# Windows PowerShell version. Run ONCE after "docker compose -f docker-compose.e5.yml up -d" (wait ~10 s first).
docker exec seg_mongo_rs3 mongosh --port 27031 --quiet --eval 'rs.initiate({_id:''rs3'',members:[{_id:0,host:''localhost:27031''},{_id:1,host:''localhost:27032''},{_id:2,host:''localhost:27033''}]}).ok'
Start-Sleep -Seconds 15
docker exec seg_mongo_rs3 mongosh --port 27031 --quiet --eval 'db.getSiblingDB(''admin'').createUser({user:''setup_admin'',pwd:''adminpw'',roles:[''root'']}); rs.status().members.map(m=>m.name+'' ''+m.stateStr)'
