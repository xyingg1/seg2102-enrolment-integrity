# Windows PowerShell version. Run ONCE after "docker compose up -d" (wait ~10 s first).
docker exec seg_mongo mongosh --quiet --eval 'rs.initiate({_id:''rs1'',members:[{_id:0,host:''localhost:27017''}]}).ok'
Start-Sleep -Seconds 10
docker exec seg_mongo mongosh --quiet --eval 'db.getSiblingDB(''admin'').createUser({user:''setup_admin'',pwd:''adminpw'',roles:[''root'']}); ''user created'''
