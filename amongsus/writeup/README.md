# AmongSus — Writeup
The solve requires the user to exploit the crsf against the crewmates and forcefully vote out one of the crewmates.
In order to do that the user has to notice that the csrf token is not validated and the vote endpoint accepts the GET request. 
The sink is `img src` in the voting screen the source is image name of the profile picture. 
Example payload:
```../../../../api/game/g3/vote?target=u3&csrf=sus```
