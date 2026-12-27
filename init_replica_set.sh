#!/usr/bin/env bash
# Run ONCE after "docker compose up -d" (wait ~10 s first).
# 1) turns the MongoDB container into replica set rs1, 2) creates the setup_admin account the scripts use.
docker exec seg_mongo mongosh --quiet --eval \
 'rs.initiate({_id:"rs1",members:[{_id:0,host:"localhost:27017"}]}).ok'
sleep 10
docker exec seg_mongo mongosh --quiet --eval \
 'db.getSiblingDB("admin").createUser({user:"setup_admin",pwd:"adminpw",roles:["root"]}); "user created"'
