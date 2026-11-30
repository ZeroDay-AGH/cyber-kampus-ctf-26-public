#!/usr/bin/env python3

import requests

HOST = 'http://localhost:5000'

r = requests.post(HOST+'/api/swipe/start')
attempt = r.json()['attempt']

points = [{'x': int(i*6), 't': int(i*6)} for i in range(101)]
# print(points)

r = requests.post(HOST+'/api/swipe', json={
    'attempt': attempt,
    'points': points
})
print(r.text)

















