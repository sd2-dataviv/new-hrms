# ZAP Scanning Report

ZAP by [Checkmarx](https://checkmarx.com/).


## Summary of Alerts

| Risk Level | Number of Alerts |
| --- | --- |
| High | 0 |
| Medium | 1 |
| Low | 5 |
| Informational | 5 |




## Insights

| Level | Reason | Site | Description | Statistic |
| --- | --- | --- | --- | --- |
| Medium | Exceeded High | http://host.docker.internal:5195 | Percentage of responses with status code 4xx | 97 % |
| Low | Warning |  | ZAP warnings logged - see the zap.log file for details | 2,497    |
| Info | Informational |  | Percentage of network failures | 1 % |
| Info | Informational | http://host.docker.internal:5195 | Percentage of responses with status code 2xx | 2 % |
| Info | Informational | http://host.docker.internal:5195 | Percentage of endpoints with content type application/json | 3 % |
| Info | Informational | http://host.docker.internal:5195 | Percentage of endpoints with content type application/problem+json | 94 % |
| Info | Informational | http://host.docker.internal:5195 | Percentage of endpoints with method DELETE | 2 % |
| Info | Informational | http://host.docker.internal:5195 | Percentage of endpoints with method GET | 60 % |
| Info | Informational | http://host.docker.internal:5195 | Percentage of endpoints with method PATCH | 3 % |
| Info | Informational | http://host.docker.internal:5195 | Percentage of endpoints with method POST | 23 % |
| Info | Informational | http://host.docker.internal:5195 | Percentage of endpoints with method PUT | 9 % |
| Info | Informational | http://host.docker.internal:5195 | Count of total endpoints | 3,005    |
| Info | Informational | http://host.docker.internal:5195 | Percentage of slow responses | 3 % |







## Alerts

| Name | Risk Level | Number of Instances |
| --- | --- | --- |
| CSP: style-src unsafe-inline | Medium | 2 |
| A Server Error response code was returned by the server | Low | 20 |
| Application Error Disclosure | Low | 2 |
| Cross-Origin-Embedder-Policy Header Missing or Invalid | Low | 3 |
| Private IP Disclosure | Low | 3 |
| Unexpected Content-Type was returned | Low | 28 |
| A Client Error response code was returned by the server | Informational | 2976 |
| Authentication Request Identified | Informational | 2 |
| Information Disclosure - Sensitive Information in URL | Informational | Systemic |
| Modern Web Application | Informational | 2 |
| Non-Storable Content | Informational | Systemic |




## Alert Detail



### [ CSP: style-src unsafe-inline ](https://www.zaproxy.org/docs/alerts/10055/)



##### Medium (High)

### Description

Content Security Policy (CSP) is an added layer of security that helps to detect and mitigate certain types of attacks. Including (but not limited to) Cross Site Scripting (XSS), and data injection attacks. These attacks are used for everything from data theft to site defacement or distribution of malware. CSP provides a set of standard HTTP headers that allow website owners to declare approved sources of content that browsers should be allowed to load on that page — covered types are JavaScript, CSS, HTML frames, fonts, images and embeddable objects such as Java applets, ActiveX, audio and video files.

* URL: http://host.docker.internal:5195/
  * Node Name: `http://host.docker.internal:5195/`
  * Method: `GET`
  * Parameter: `Content-Security-Policy`
  * Attack: ``
  * Evidence: `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: https://tile.openstreetmap.org; font-src 'self' data:; connect-src 'self' wss://host.docker.internal:5195 ws://host.docker.internal:5195; media-src 'self' blob:; worker-src 'self'; frame-src 'self' blob: https://www.youtube-nocookie.com; form-action 'self'; frame-ancestors 'self'; object-src 'none'; base-uri 'self'`
  * Other Info: `style-src includes unsafe-inline.`
* URL: http://host.docker.internal:5195/integrations%3Ftab=apps&connected=0&why=This%2520sign-in%2520link%2520is%2520old%253A%2520start%2520the%2520connection%2520again
  * Node Name: `http://host.docker.internal:5195/integrations (connected,tab,why)`
  * Method: `GET`
  * Parameter: `Content-Security-Policy`
  * Attack: ``
  * Evidence: `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: https://tile.openstreetmap.org; font-src 'self' data:; connect-src 'self' wss://host.docker.internal:5195 ws://host.docker.internal:5195; media-src 'self' blob:; worker-src 'self'; frame-src 'self' blob: https://www.youtube-nocookie.com; form-action 'self'; frame-ancestors 'self'; object-src 'none'; base-uri 'self'`
  * Other Info: `style-src includes unsafe-inline.`


Instances: 2

### Solution

Ensure that your web server, application server, load balancer, etc. is properly configured to set the Content-Security-Policy header.

### Reference


* [ https://www.w3.org/TR/CSP/ ](https://www.w3.org/TR/CSP/)
* [ https://caniuse.com/#search=content+security+policy ](https://caniuse.com/#search=content+security+policy)
* [ https://content-security-policy.com/ ](https://content-security-policy.com/)
* [ https://github.com/HtmlUnit/htmlunit-csp ](https://github.com/HtmlUnit/htmlunit-csp)
* [ https://web.dev/articles/csp#resource-options ](https://web.dev/articles/csp#resource-options)


#### CWE Id: [ 693 ](https://cwe.mitre.org/data/definitions/693.html)


#### WASC Id: 15

#### Source ID: 3

### [ A Server Error response code was returned by the server ](https://www.zaproxy.org/docs/alerts/100000/)



##### Low (High)

### Description

A response code of 500 was returned by the server.
This may indicate that the application is failing to handle unexpected input correctly.
Raised by the 'Alert on HTTP Response Code Error' script

* URL: http://host.docker.internal:5195/api/exits%3Fstatus=%2500&kind=&q=
  * Node Name: `http://host.docker.internal:5195/api/exits (kind,q,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `500`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feedback/people%3Fq=%2500
  * Node Name: `http://host.docker.internal:5195/api/feedback/people (q)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `500`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/goals/me%3Fcategory=%2500
  * Node Name: `http://host.docker.internal:5195/api/goals/me (category)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `500`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/hr-policies%3Fcategory=%2500&search=ZAP&active_only=true
  * Node Name: `http://host.docker.internal:5195/api/hr-policies (active_only,category,search)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `500`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/iclock/getrequest%3FSN=%2500&INFO=
  * Node Name: `http://host.docker.internal:5195/api/iclock/getrequest (INFO,SN)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `500`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/iclock/ping%3FSN=%2500
  * Node Name: `http://host.docker.internal:5195/api/iclock/ping (SN)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `500`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys/tasks/mine%3Fstatus=%2500
  * Node Name: `http://host.docker.internal:5195/api/journeys/tasks/mine (status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `500`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/leaves/comp-off%3Fscope=mine&status=%2500
  * Node Name: `http://host.docker.internal:5195/api/leaves/comp-off (scope,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `500`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/okrs%3Fscope=mine&period=%2500
  * Node Name: `http://host.docker.internal:5195/api/okrs (period,scope)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `500`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/okrs/tree%3Fperiod=%2500
  * Node Name: `http://host.docker.internal:5195/api/okrs/tree (period)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `500`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/people%3Fq=%2500
  * Node Name: `http://host.docker.internal:5195/api/performance/people (q)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `500`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tasks/me%3Fstatus=%2500
  * Node Name: `http://host.docker.internal:5195/api/tasks/me (status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `500`
  * Other Info: ``
* URL: http://host.docker.internal:5195/iclock/getrequest%3FSN=%2500&INFO=
  * Node Name: `http://host.docker.internal:5195/iclock/getrequest (INFO,SN)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `500`
  * Other Info: ``
* URL: http://host.docker.internal:5195/iclock/ping%3FSN=%2500
  * Node Name: `http://host.docker.internal:5195/iclock/ping (SN)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `500`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/deflect
  * Node Name: `http://host.docker.internal:5195/api/help/deflect ()({q,article_ids:[{}],category_id,helped})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `500`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/iclock/cdata%3FSN=http%253A%252F%252Fwww.google.com%252F&table=&Stamp=
  * Node Name: `http://host.docker.internal:5195/api/iclock/cdata (SN,Stamp,table)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `500`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/iclock/devicecmd%3FSN=cat+%252Fetc%252Fpasswd
  * Node Name: `http://host.docker.internal:5195/api/iclock/devicecmd (SN)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `500`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/push/unsubscribe
  * Node Name: `http://host.docker.internal:5195/api/push/unsubscribe ()({endpoint})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `500`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/incidents
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/incidents ()({location_id,line_id,occurred_at,kind,description,actions,people:[{}],days_lost})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `500`
  * Other Info: ``
* URL: http://host.docker.internal:5195/iclock/devicecmd%3FSN=%2500
  * Node Name: `http://host.docker.internal:5195/iclock/devicecmd (SN)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `500`
  * Other Info: ``


Instances: 20

### Solution



### Reference



#### CWE Id: [ 388 ](https://cwe.mitre.org/data/definitions/388.html)


#### WASC Id: 20

#### Source ID: 4

### [ Application Error Disclosure ](https://www.zaproxy.org/docs/alerts/90022/)



##### Low (Medium)

### Description

This page contains an error/warning message that may disclose sensitive information like the location of the file that produced the unhandled exception. This information can be used to launch further attacks against the web application. The alert could be a false positive if the error message is found inside a documentation page.

* URL: http://host.docker.internal:5195/api/help/deflect
  * Node Name: `http://host.docker.internal:5195/api/help/deflect ()({q,article_ids:[{}],category_id,helped})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `HTTP/1.1 500 Internal Server Error`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/incidents
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/incidents ()({location_id,line_id,occurred_at,kind,description,actions,people:[{}],days_lost})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `HTTP/1.1 500 Internal Server Error`
  * Other Info: ``


Instances: 2

### Solution

Review the source code of this page. Implement custom error pages. Consider implementing a mechanism to provide a unique error reference/identifier to the client (browser) while logging the details on the server side and not exposing them to the user.

### Reference



#### CWE Id: [ 550 ](https://cwe.mitre.org/data/definitions/550.html)


#### WASC Id: 13

#### Source ID: 3

### [ Cross-Origin-Embedder-Policy Header Missing or Invalid ](https://www.zaproxy.org/docs/alerts/90004/)



##### Low (Medium)

### Description

Cross-Origin-Embedder-Policy header is a response header that prevents a document from loading any cross-origin resources that don't explicitly grant the document permission (using CORP or CORS).

* URL: http://host.docker.internal:5195/
  * Node Name: `http://host.docker.internal:5195/`
  * Method: `GET`
  * Parameter: `Cross-Origin-Embedder-Policy`
  * Attack: ``
  * Evidence: ``
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/hiring/10/indeed.xml
  * Node Name: `http://host.docker.internal:5195/api/public/hiring/10/indeed.xml`
  * Method: `GET`
  * Parameter: `Cross-Origin-Embedder-Policy`
  * Attack: ``
  * Evidence: ``
  * Other Info: ``
* URL: http://host.docker.internal:5195/integrations%3Ftab=apps&connected=0&why=This%2520sign-in%2520link%2520is%2520old%253A%2520start%2520the%2520connection%2520again
  * Node Name: `http://host.docker.internal:5195/integrations (connected,tab,why)`
  * Method: `GET`
  * Parameter: `Cross-Origin-Embedder-Policy`
  * Attack: ``
  * Evidence: ``
  * Other Info: ``


Instances: 3

### Solution

Ensure that the application/web server sets the Cross-Origin-Embedder-Policy header appropriately, and that it sets the Cross-Origin-Embedder-Policy header to 'require-corp' for documents.
If possible, ensure that the end user uses a standards-compliant and modern web browser that supports the Cross-Origin-Embedder-Policy header (https://caniuse.com/mdn-http_headers_cross-origin-embedder-policy).

### Reference


* [ https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Cross-Origin-Embedder-Policy ](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Cross-Origin-Embedder-Policy)


#### CWE Id: [ 693 ](https://cwe.mitre.org/data/definitions/693.html)


#### WASC Id: 14

#### Source ID: 3

### [ Private IP Disclosure ](https://www.zaproxy.org/docs/alerts/2/)



##### Low (Medium)

### Description

A private IP (such as 10.x.x.x, 172.x.x.x, 192.168.x.x) or an Amazon EC2 private hostname (for example, ip-10-0-56-78) has been found in the HTTP response body. This information might be helpful for further attacks targeting internal systems.

* URL: http://host.docker.internal:5195/api/analytics/me/activity%3Flimit=25
  * Node Name: `http://host.docker.internal:5195/api/analytics/me/activity (limit)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `172.21.0.1`
  * Other Info: `172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
`
* URL: http://host.docker.internal:5195/api/security/sessions
  * Node Name: `http://host.docker.internal:5195/api/security/sessions`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `172.21.0.1`
  * Other Info: `172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
`
* URL: http://host.docker.internal:5195/api/security/sign-ins
  * Node Name: `http://host.docker.internal:5195/api/security/sign-ins`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `172.21.0.1`
  * Other Info: `172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
`


Instances: 3

### Solution

Remove the private IP address from the HTTP response body. For comments, use JSP/ASP/PHP comment instead of HTML/JavaScript comment which can be seen by client browsers.

### Reference


* [ https://datatracker.ietf.org/doc/html/rfc1918 ](https://datatracker.ietf.org/doc/html/rfc1918)


#### CWE Id: [ 497 ](https://cwe.mitre.org/data/definitions/497.html)


#### WASC Id: 13

#### Source ID: 3

### [ Unexpected Content-Type was returned ](https://www.zaproxy.org/docs/alerts/100001/)



##### Low (High)

### Description

A Content-Type of text/html was returned by the server.
This is not one of the types expected to be returned by an API.
Raised by the 'Alert on Unexpected Content Types' script

* URL: http://host.docker.internal:5195
  * Node Name: `http://host.docker.internal:5195`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `text/html`
  * Other Info: ``
* URL: http://host.docker.internal:5195/
  * Node Name: `http://host.docker.internal:5195/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `text/html`
  * Other Info: ``
* URL: http://host.docker.internal:5195/541331358830813144
  * Node Name: `http://host.docker.internal:5195/541331358830813144`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `text/html`
  * Other Info: ``
* URL: http://host.docker.internal:5195/887227442465590864
  * Node Name: `http://host.docker.internal:5195/887227442465590864`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `text/html`
  * Other Info: ``
* URL: http://host.docker.internal:5195/actuator/health
  * Node Name: `http://host.docker.internal:5195/actuator/health`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `text/html`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api
  * Node Name: `http://host.docker.internal:5195/api`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `text/html`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/iclock
  * Node Name: `http://host.docker.internal:5195/api/iclock`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `text/html`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/me/export
  * Node Name: `http://host.docker.internal:5195/api/privacy/me/export`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `application/zip`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/app/qr.png%3Forigin=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/public/app/qr.png (origin)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `image/png`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/apps/callback%3F=&code=code
  * Node Name: `http://host.docker.internal:5195/api/public/apps/callback (code)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `text/html`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/apps/callback%3Fstate=Oklahoma&code=code
  * Node Name: `http://host.docker.internal:5195/api/public/apps/callback (code,state)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `text/html`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/apps/callback%3Fstate=Oklahoma&=
  * Node Name: `http://host.docker.internal:5195/api/public/apps/callback (state)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `text/html`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/me/statement.pdf%3F=
  * Node Name: `http://host.docker.internal:5195/api/tax/me/statement.pdf`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `application/pdf`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/me/statement.pdf%3Ffy=
  * Node Name: `http://host.docker.internal:5195/api/tax/me/statement.pdf (fy)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `application/pdf`
  * Other Info: ``
* URL: http://host.docker.internal:5195/computeMetadata/v1/
  * Node Name: `http://host.docker.internal:5195/computeMetadata/v1/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `text/html`
  * Other Info: ``
* URL: http://host.docker.internal:5195/iclock
  * Node Name: `http://host.docker.internal:5195/iclock`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `text/html`
  * Other Info: ``
* URL: http://host.docker.internal:5195/integrations%3Ftab=apps&connected=0
  * Node Name: `http://host.docker.internal:5195/integrations (connected,tab)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `text/html`
  * Other Info: ``
* URL: http://host.docker.internal:5195/integrations%3Ftab=apps&connected=0&why=This%2520sign-in%2520link%2520is%2520old%253A%2520start%2520the%2520connection%2520again
  * Node Name: `http://host.docker.internal:5195/integrations (connected,tab,why)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `text/html`
  * Other Info: ``
* URL: http://host.docker.internal:5195/integrations%3F=&connected=0&why=This+sign-in+link+is+old%253A+start+the+connection+again
  * Node Name: `http://host.docker.internal:5195/integrations (connected,why)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `text/html`
  * Other Info: ``
* URL: http://host.docker.internal:5195/integrations%3Ftab=apps&=&why=This+sign-in+link+is+old%253A+start+the+connection+again
  * Node Name: `http://host.docker.internal:5195/integrations (tab,why)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `text/html`
  * Other Info: ``
* URL: http://host.docker.internal:5195/integrations/
  * Node Name: `http://host.docker.internal:5195/integrations/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `text/html`
  * Other Info: ``
* URL: http://host.docker.internal:5195/latest/meta-data/
  * Node Name: `http://host.docker.internal:5195/latest/meta-data/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `text/html`
  * Other Info: ``
* URL: http://host.docker.internal:5195/metadata/instance
  * Node Name: `http://host.docker.internal:5195/metadata/instance`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `text/html`
  * Other Info: ``
* URL: http://host.docker.internal:5195/metadata/v1
  * Node Name: `http://host.docker.internal:5195/metadata/v1`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `text/html`
  * Other Info: ``
* URL: http://host.docker.internal:5195/opc/v1/instance/
  * Node Name: `http://host.docker.internal:5195/opc/v1/instance/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `text/html`
  * Other Info: ``
* URL: http://host.docker.internal:5195/opc/v2/instance/
  * Node Name: `http://host.docker.internal:5195/opc/v2/instance/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `text/html`
  * Other Info: ``
* URL: http://host.docker.internal:5195/openstack/latest/meta_data.json
  * Node Name: `http://host.docker.internal:5195/openstack/latest/meta_data.json`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `text/html`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/llm/query/stream
  * Node Name: `http://host.docker.internal:5195/api/llm/query/stream ()({question,history:[{role,content}]})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `text/event-stream`
  * Other Info: ``


Instances: 28

### Solution



### Reference




#### Source ID: 4

### [ A Client Error response code was returned by the server ](https://www.zaproxy.org/docs/alerts/100000/)



##### Informational (High)

### Description

A response code of 401 was returned by the server.
This may indicate that the application is failing to handle unexpected input correctly.
Raised by the 'Alert on HTTP Response Code Error' script

* URL: http://host.docker.internal:5195/api/agreements/10
  * Node Name: `http://host.docker.internal:5195/api/agreements/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/10/estamp
  * Node Name: `http://host.docker.internal:5195/api/agreements/10/estamp`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/ai/eval-cases/10
  * Node Name: `http://host.docker.internal:5195/api/ai/eval-cases/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/awards/nominations/10
  * Node Name: `http://host.docker.internal:5195/api/awards/nominations/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benchmarks/sources/10
  * Node Name: `http://host.docker.internal:5195/api/benchmarks/sources/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/challans/10
  * Node Name: `http://host.docker.internal:5195/api/compliance/challans/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/deductions/10
  * Node Name: `http://host.docker.internal:5195/api/compliance/deductions/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/dues/challans/10
  * Node Name: `http://host.docker.internal:5195/api/compliance/dues/challans/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/minimum-wages/10
  * Node Name: `http://host.docker.internal:5195/api/compliance/minimum-wages/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/pt-exemptions/10
  * Node Name: `http://host.docker.internal:5195/api/compliance/pt-exemptions/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/rates/10
  * Node Name: `http://host.docker.internal:5195/api/compliance/rates/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/departments/10
  * Node Name: `http://host.docker.internal:5195/api/departments/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/cameras/10
  * Node Name: `http://host.docker.internal:5195/api/devices/cameras/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/servers/10
  * Node Name: `http://host.docker.internal:5195/api/devices/servers/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/employees/10
  * Node Name: `http://host.docker.internal:5195/api/employees/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/claims/10/lines/10
  * Node Name: `http://host.docker.internal:5195/api/expenses/claims/10/lines/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `409`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/claims/10/lines/10/receipt
  * Node Name: `http://host.docker.internal:5195/api/expenses/claims/10/lines/10/receipt`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `409`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/face/cameras/camera_id
  * Node Name: `http://host.docker.internal:5195/api/face/cameras/camera_id`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/face/employees/10
  * Node Name: `http://host.docker.internal:5195/api/face/employees/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feed/comments/10
  * Node Name: `http://host.docker.internal:5195/api/feed/comments/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feed/posts/10/reactions/kind
  * Node Name: `http://host.docker.internal:5195/api/feed/posts/10/reactions/kind`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feedback/requests/10
  * Node Name: `http://host.docker.internal:5195/api/feedback/requests/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/allowances/10
  * Node Name: `http://host.docker.internal:5195/api/gulf/allowances/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/articles/10
  * Node Name: `http://host.docker.internal:5195/api/help/articles/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/committee/10
  * Node Name: `http://host.docker.internal:5195/api/help/committee/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/holidays/10
  * Node Name: `http://host.docker.internal:5195/api/holidays/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/hr-access-roles/10
  * Node Name: `http://host.docker.internal:5195/api/hr-access-roles/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/hr-policies/10
  * Node Name: `http://host.docker.internal:5195/api/hr-policies/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/api-keys/10
  * Node Name: `http://host.docker.internal:5195/api/integrations/api-keys/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/chat-channels/10
  * Node Name: `http://host.docker.internal:5195/api/integrations/chat-channels/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/webhooks/10
  * Node Name: `http://host.docker.internal:5195/api/integrations/webhooks/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys/templates/10
  * Node Name: `http://host.docker.internal:5195/api/journeys/templates/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/kiosks/10
  * Node Name: `http://host.docker.internal:5195/api/kiosks/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/courses/10
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/courses/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/rules/10
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/rules/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/manpower/plans/10
  * Node Name: `http://host.docker.internal:5195/api/manpower/plans/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/oauth/connected/10
  * Node Name: `http://host.docker.internal:5195/api/oauth/connected/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/okrs/10
  * Node Name: `http://host.docker.internal:5195/api/okrs/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/okrs/key-results/10
  * Node Name: `http://host.docker.internal:5195/api/okrs/key-results/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/one-on-ones/items/10
  * Node Name: `http://host.docker.internal:5195/api/one-on-ones/items/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/org/documents/10
  * Node Name: `http://host.docker.internal:5195/api/org/documents/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/certificates/10
  * Node Name: `http://host.docker.internal:5195/api/payees/certificates/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/holds/10
  * Node Name: `http://host.docker.internal:5195/api/payroll/holds/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/inputs/item/10
  * Node Name: `http://host.docker.internal:5195/api/payroll/inputs/item/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/off-cycle/10
  * Node Name: `http://host.docker.internal:5195/api/payroll/off-cycle/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/off-cycle/10/people/10
  * Node Name: `http://host.docker.internal:5195/api/payroll/off-cycle/10/people/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/notices/10
  * Node Name: `http://host.docker.internal:5195/api/privacy/notices/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/profile/requests/10
  * Node Name: `http://host.docker.internal:5195/api/profile/requests/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/join/token/files/10
  * Node Name: `http://host.docker.internal:5195/api/public/join/token/files/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/slots/10
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/slots/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/reports/10
  * Node Name: `http://host.docker.internal:5195/api/report-builder/reports/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/reports/schedules/10
  * Node Name: `http://host.docker.internal:5195/api/reports/schedules/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/scim/v2/Users/user_id
  * Node Name: `http://host.docker.internal:5195/api/scim/v2/Users/user_id`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/devices/10
  * Node Name: `http://host.docker.internal:5195/api/security/devices/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/sessions/10
  * Node Name: `http://host.docker.internal:5195/api/security/sessions/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shifts/10
  * Node Name: `http://host.docker.internal:5195/api/shifts/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shifts/assignments/10
  * Node Name: `http://host.docker.internal:5195/api/shifts/assignments/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/sso/admin/providers/10
  * Node Name: `http://host.docker.internal:5195/api/sso/admin/providers/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/surveys/admin/10
  * Node Name: `http://host.docker.internal:5195/api/surveys/admin/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tasks/10
  * Node Name: `http://host.docker.internal:5195/api/tasks/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/me/proofs/10
  * Node Name: `http://host.docker.internal:5195/api/tax/me/proofs/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/workflow/automations/10
  * Node Name: `http://host.docker.internal:5195/api/workflow/automations/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/workflow/delegations/10
  * Node Name: `http://host.docker.internal:5195/api/workflow/delegations/10`
  * Method: `DELETE`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/
  * Node Name: `http://host.docker.internal:5195/api/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/7115970240600816778
  * Node Name: `http://host.docker.internal:5195/api/7115970240600816778`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/access-requests
  * Node Name: `http://host.docker.internal:5195/api/access-requests`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/access-requests/10
  * Node Name: `http://host.docker.internal:5195/api/access-requests/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/access-requests/10/
  * Node Name: `http://host.docker.internal:5195/api/access-requests/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/access-requests/10/4844688291531097475
  * Node Name: `http://host.docker.internal:5195/api/access-requests/10/4844688291531097475`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/access-requests/5636970858919233734
  * Node Name: `http://host.docker.internal:5195/api/access-requests/5636970858919233734`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/access-reviews
  * Node Name: `http://host.docker.internal:5195/api/access-reviews`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/access-reviews/10
  * Node Name: `http://host.docker.internal:5195/api/access-reviews/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/access-reviews/10%3Fwho=&pending=false&q=
  * Node Name: `http://host.docker.internal:5195/api/access-reviews/10 (pending,q,who)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/access-reviews/10/7173185400476155925
  * Node Name: `http://host.docker.internal:5195/api/access-reviews/10/7173185400476155925`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/access-reviews/10/export.xlsx
  * Node Name: `http://host.docker.internal:5195/api/access-reviews/10/export.xlsx`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/access-reviews/1935633732123028942
  * Node Name: `http://host.docker.internal:5195/api/access-reviews/1935633732123028942`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/access-reviews/items
  * Node Name: `http://host.docker.internal:5195/api/access-reviews/items`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/access-reviews/items/10
  * Node Name: `http://host.docker.internal:5195/api/access-reviews/items/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/access-reviews/items/10/
  * Node Name: `http://host.docker.internal:5195/api/access-reviews/items/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/access-reviews/items/10/1627643610264945136
  * Node Name: `http://host.docker.internal:5195/api/access-reviews/items/10/1627643610264945136`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/access-reviews/items/4084758736553481221
  * Node Name: `http://host.docker.internal:5195/api/access-reviews/items/4084758736553481221`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/advances
  * Node Name: `http://host.docker.internal:5195/api/advances`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/advances%3Fstatus=&year=&month=
  * Node Name: `http://host.docker.internal:5195/api/advances (month,status,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/advances/10
  * Node Name: `http://host.docker.internal:5195/api/advances/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/advances/10/
  * Node Name: `http://host.docker.internal:5195/api/advances/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/advances/10/1517924723290587232
  * Node Name: `http://host.docker.internal:5195/api/advances/10/1517924723290587232`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/advances/6760601545355901987
  * Node Name: `http://host.docker.internal:5195/api/advances/6760601545355901987`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/advances/me/10
  * Node Name: `http://host.docker.internal:5195/api/advances/me/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/advances/me/10/
  * Node Name: `http://host.docker.internal:5195/api/advances/me/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/advances/me/10/7589674297901380353
  * Node Name: `http://host.docker.internal:5195/api/advances/me/10/7589674297901380353`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/advances/me/150967982391197901
  * Node Name: `http://host.docker.internal:5195/api/advances/me/150967982391197901`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/advances/not-computed%3Fyear=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/advances/not-computed (month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/advances/outstanding
  * Node Name: `http://host.docker.internal:5195/api/advances/outstanding`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/advances/settings%3Fentity_id=
  * Node Name: `http://host.docker.internal:5195/api/advances/settings (entity_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agencies
  * Node Name: `http://host.docker.internal:5195/api/agencies`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agencies/10
  * Node Name: `http://host.docker.internal:5195/api/agencies/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agencies/10/1783512450022594062
  * Node Name: `http://host.docker.internal:5195/api/agencies/10/1783512450022594062`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agencies/10/summary%3Fyear=&month=
  * Node Name: `http://host.docker.internal:5195/api/agencies/10/summary (month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agencies/10/summary.xlsx%3Fyear=&month=
  * Node Name: `http://host.docker.internal:5195/api/agencies/10/summary.xlsx (month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agencies/2758773398824362281
  * Node Name: `http://host.docker.internal:5195/api/agencies/2758773398824362281`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements
  * Node Name: `http://host.docker.internal:5195/api/agreements`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements%3Fstatus=&kind=&q=&batch=&employee_id=&candidate_id=&payee_id=&limit=200
  * Node Name: `http://host.docker.internal:5195/api/agreements (batch,candidate_id,employee_id,kind,limit,payee_id,q,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/10
  * Node Name: `http://host.docker.internal:5195/api/agreements/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/10/1025059338035320255
  * Node Name: `http://host.docker.internal:5195/api/agreements/10/1025059338035320255`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/10/document
  * Node Name: `http://host.docker.internal:5195/api/agreements/10/document`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/10/final
  * Node Name: `http://host.docker.internal:5195/api/agreements/10/final`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/10/pages
  * Node Name: `http://host.docker.internal:5195/api/agreements/10/pages`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/10/pages/10
  * Node Name: `http://host.docker.internal:5195/api/agreements/10/pages/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/10/pages/2198983082098047515
  * Node Name: `http://host.docker.internal:5195/api/agreements/10/pages/2198983082098047515`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/10/signers
  * Node Name: `http://host.docker.internal:5195/api/agreements/10/signers`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/10/signers/
  * Node Name: `http://host.docker.internal:5195/api/agreements/10/signers/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/10/signers/10
  * Node Name: `http://host.docker.internal:5195/api/agreements/10/signers/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/10/signers/10/
  * Node Name: `http://host.docker.internal:5195/api/agreements/10/signers/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/10/signers/10/6114677116640050149
  * Node Name: `http://host.docker.internal:5195/api/agreements/10/signers/10/6114677116640050149`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/10/signers/2578174381509969785
  * Node Name: `http://host.docker.internal:5195/api/agreements/10/signers/2578174381509969785`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/4261524876212661802
  * Node Name: `http://host.docker.internal:5195/api/agreements/4261524876212661802`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/mine
  * Node Name: `http://host.docker.internal:5195/api/agreements/mine`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/mine/10
  * Node Name: `http://host.docker.internal:5195/api/agreements/mine/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/mine/10/2045266455013180127
  * Node Name: `http://host.docker.internal:5195/api/agreements/mine/10/2045266455013180127`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/mine/10/final
  * Node Name: `http://host.docker.internal:5195/api/agreements/mine/10/final`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/mine/10/pages
  * Node Name: `http://host.docker.internal:5195/api/agreements/mine/10/pages`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/mine/10/pages/
  * Node Name: `http://host.docker.internal:5195/api/agreements/mine/10/pages/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/mine/10/pages/10
  * Node Name: `http://host.docker.internal:5195/api/agreements/mine/10/pages/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/mine/10/pages/8330106705007460321
  * Node Name: `http://host.docker.internal:5195/api/agreements/mine/10/pages/8330106705007460321`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/mine/7942318469490209714
  * Node Name: `http://host.docker.internal:5195/api/agreements/mine/7942318469490209714`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/starters
  * Node Name: `http://host.docker.internal:5195/api/agreements/starters`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/starters/3632693590850987523
  * Node Name: `http://host.docker.internal:5195/api/agreements/starters/3632693590850987523`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/starters/key
  * Node Name: `http://host.docker.internal:5195/api/agreements/starters/key`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/templates
  * Node Name: `http://host.docker.internal:5195/api/agreements/templates`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/templates%3Factive=
  * Node Name: `http://host.docker.internal:5195/api/agreements/templates (active)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/templates/8119862676494493038
  * Node Name: `http://host.docker.internal:5195/api/agreements/templates/8119862676494493038`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/ai
  * Node Name: `http://host.docker.internal:5195/api/ai`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/ai/
  * Node Name: `http://host.docker.internal:5195/api/ai/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/ai/5972131817460829350
  * Node Name: `http://host.docker.internal:5195/api/ai/5972131817460829350`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/ai/eval-cases
  * Node Name: `http://host.docker.internal:5195/api/ai/eval-cases`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/ai/eval-cases/8633477026695032543
  * Node Name: `http://host.docker.internal:5195/api/ai/eval-cases/8633477026695032543`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/ai/insights%3Fdays=7
  * Node Name: `http://host.docker.internal:5195/api/ai/insights (days)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/ai/settings%3Frefresh=false
  * Node Name: `http://host.docker.internal:5195/api/ai/settings (refresh)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/ai/traces
  * Node Name: `http://host.docker.internal:5195/api/ai/traces`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/ai/traces%3Fdays=7&only=&limit=100
  * Node Name: `http://host.docker.internal:5195/api/ai/traces (days,limit,only)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/ai/traces/746877806517702725
  * Node Name: `http://host.docker.internal:5195/api/ai/traces/746877806517702725`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/ai/traces/trace_id
  * Node Name: `http://host.docker.internal:5195/api/ai/traces/trace_id`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/ai/traces/trace_id/6332766573627108358
  * Node Name: `http://host.docker.internal:5195/api/ai/traces/trace_id/6332766573627108358`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/alerts
  * Node Name: `http://host.docker.internal:5195/api/alerts`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/alerts/
  * Node Name: `http://host.docker.internal:5195/api/alerts/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/alerts/1122319224874496074
  * Node Name: `http://host.docker.internal:5195/api/alerts/1122319224874496074`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/alerts/preview
  * Node Name: `http://host.docker.internal:5195/api/alerts/preview`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/analytics
  * Node Name: `http://host.docker.internal:5195/api/analytics`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/analytics/
  * Node Name: `http://host.docker.internal:5195/api/analytics/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/analytics/8419099194451721785
  * Node Name: `http://host.docker.internal:5195/api/analytics/8419099194451721785`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/analytics/anomalies
  * Node Name: `http://host.docker.internal:5195/api/analytics/anomalies`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/analytics/attrition
  * Node Name: `http://host.docker.internal:5195/api/analytics/attrition`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/analytics/dashboard
  * Node Name: `http://host.docker.internal:5195/api/analytics/dashboard`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/analytics/me
  * Node Name: `http://host.docker.internal:5195/api/analytics/me`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/analytics/me/
  * Node Name: `http://host.docker.internal:5195/api/analytics/me/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/analytics/me/8436391822322499160
  * Node Name: `http://host.docker.internal:5195/api/analytics/me/8436391822322499160`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/analytics/me/activity%3Flimit=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/analytics/me/activity (limit)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/analytics/me/attendance%3Fmonth=10&year=10
  * Node Name: `http://host.docker.internal:5195/api/analytics/me/attendance (month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/analytics/me/leave%3Fyear=10
  * Node Name: `http://host.docker.internal:5195/api/analytics/me/leave (year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/analytics/me/trend%3Fmonths=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/analytics/me/trend (months)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/analytics/org
  * Node Name: `http://host.docker.internal:5195/api/analytics/org`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/analytics/org/
  * Node Name: `http://host.docker.internal:5195/api/analytics/org/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/analytics/org/4776567488884173206
  * Node Name: `http://host.docker.internal:5195/api/analytics/org/4776567488884173206`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/analytics/org/attendance%3Fmonth=10&year=10&department=&designation=&employment_type=&manager_id=&active_only=true
  * Node Name: `http://host.docker.internal:5195/api/analytics/org/attendance (active_only,department,designation,employment_type,manager_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/analytics/org/filters
  * Node Name: `http://host.docker.internal:5195/api/analytics/org/filters`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/analytics/org/headcount%3Fdepartment=&designation=&employment_type=&manager_id=&active_only=true
  * Node Name: `http://host.docker.internal:5195/api/analytics/org/headcount (active_only,department,designation,employment_type,manager_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/analytics/org/leave%3Fyear=10&department=&designation=&employment_type=&manager_id=&active_only=true
  * Node Name: `http://host.docker.internal:5195/api/analytics/org/leave (active_only,department,designation,employment_type,manager_id,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/analytics/productivity%3Fmonth=10&year=10
  * Node Name: `http://host.docker.internal:5195/api/analytics/productivity (month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/assets
  * Node Name: `http://host.docker.internal:5195/api/assets`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/assets%3Fq=&category_id=&status=&location_id=&holder_id=&soon=false
  * Node Name: `http://host.docker.internal:5195/api/assets (category_id,holder_id,location_id,q,soon,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/assets/10
  * Node Name: `http://host.docker.internal:5195/api/assets/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/assets/10/9198408346889080839
  * Node Name: `http://host.docker.internal:5195/api/assets/10/9198408346889080839`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/assets/8523192196812677088
  * Node Name: `http://host.docker.internal:5195/api/assets/8523192196812677088`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/assets/alerts
  * Node Name: `http://host.docker.internal:5195/api/assets/alerts`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/assets/categories
  * Node Name: `http://host.docker.internal:5195/api/assets/categories`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/assets/categories/2343559644208705563
  * Node Name: `http://host.docker.internal:5195/api/assets/categories/2343559644208705563`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/assets/labels.pdf%3Fids=ids
  * Node Name: `http://host.docker.internal:5195/api/assets/labels.pdf (ids)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/assets/people%3Fq=
  * Node Name: `http://host.docker.internal:5195/api/assets/people (q)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/assets/report
  * Node Name: `http://host.docker.internal:5195/api/assets/report`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/assets/sites
  * Node Name: `http://host.docker.internal:5195/api/assets/sites`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/attendance
  * Node Name: `http://host.docker.internal:5195/api/attendance`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/attendance/
  * Node Name: `http://host.docker.internal:5195/api/attendance/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/attendance/1868618357769826733
  * Node Name: `http://host.docker.internal:5195/api/attendance/1868618357769826733`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/attendance/camera-log%3Fdate=&device=&employee_id=
  * Node Name: `http://host.docker.internal:5195/api/attendance/camera-log (date,device,employee_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/attendance/corrections%3Fscope=http%253A%252F%252Fwww.google.com%252F&status=all&limit=200
  * Node Name: `http://host.docker.internal:5195/api/attendance/corrections (limit,scope,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/attendance/corrections/10
  * Node Name: `http://host.docker.internal:5195/api/attendance/corrections/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/attendance/corrections/10/
  * Node Name: `http://host.docker.internal:5195/api/attendance/corrections/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/attendance/corrections/10/4594877443489890504
  * Node Name: `http://host.docker.internal:5195/api/attendance/corrections/10/4594877443489890504`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/attendance/corrections/4857858639622844670
  * Node Name: `http://host.docker.internal:5195/api/attendance/corrections/4857858639622844670`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/attendance/daily-punches%3Fdate=&location_id=&page=&size=100&q=&status=
  * Node Name: `http://host.docker.internal:5195/api/attendance/daily-punches (date,location_id,page,q,size,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/attendance/live%3Fafter=
  * Node Name: `http://host.docker.internal:5195/api/attendance/live (after)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/attendance/monthly-report
  * Node Name: `http://host.docker.internal:5195/api/attendance/monthly-report`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/attendance/monthly-report/
  * Node Name: `http://host.docker.internal:5195/api/attendance/monthly-report/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/attendance/monthly-report/10%3Fmonth=10&year=10
  * Node Name: `http://host.docker.internal:5195/api/attendance/monthly-report/10 (month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/attendance/monthly-report/8678222524877667056
  * Node Name: `http://host.docker.internal:5195/api/attendance/monthly-report/8678222524877667056`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/attendance/punches
  * Node Name: `http://host.docker.internal:5195/api/attendance/punches`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/attendance/punches/
  * Node Name: `http://host.docker.internal:5195/api/attendance/punches/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/attendance/punches/10
  * Node Name: `http://host.docker.internal:5195/api/attendance/punches/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/attendance/punches/10/
  * Node Name: `http://host.docker.internal:5195/api/attendance/punches/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/attendance/punches/10/7280969547205435212
  * Node Name: `http://host.docker.internal:5195/api/attendance/punches/10/7280969547205435212`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/attendance/punches/10/photo
  * Node Name: `http://host.docker.internal:5195/api/attendance/punches/10/photo`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/attendance/punches/3378808183217174557
  * Node Name: `http://host.docker.internal:5195/api/attendance/punches/3378808183217174557`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/attendance/summary
  * Node Name: `http://host.docker.internal:5195/api/attendance/summary`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/attendance/summary/
  * Node Name: `http://host.docker.internal:5195/api/attendance/summary/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/attendance/summary/10
  * Node Name: `http://host.docker.internal:5195/api/attendance/summary/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/attendance/summary/8719493983734931683
  * Node Name: `http://host.docker.internal:5195/api/attendance/summary/8719493983734931683`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/attendance/today%3Flocation_id=&page=&size=100
  * Node Name: `http://host.docker.internal:5195/api/attendance/today (location_id,page,size)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/audit
  * Node Name: `http://host.docker.internal:5195/api/audit`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/audit/
  * Node Name: `http://host.docker.internal:5195/api/audit/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/audit/5844422376597502074
  * Node Name: `http://host.docker.internal:5195/api/audit/5844422376597502074`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/audit/logs%3Flimit=50&offset=0&action=&status=&employee_id=&date_from=&date_to=
  * Node Name: `http://host.docker.internal:5195/api/audit/logs (action,date_from,date_to,employee_id,limit,offset,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/audit/security-events%3Flimit=50
  * Node Name: `http://host.docker.internal:5195/api/audit/security-events (limit)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth
  * Node Name: `http://host.docker.internal:5195/api/auth`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/
  * Node Name: `http://host.docker.internal:5195/api/auth/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/2549690726169661080
  * Node Name: `http://host.docker.internal:5195/api/auth/2549690726169661080`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/code
  * Node Name: `http://host.docker.internal:5195/api/auth/code`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/code/
  * Node Name: `http://host.docker.internal:5195/api/auth/code/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/code/5400568416706305248
  * Node Name: `http://host.docker.internal:5195/api/auth/code/5400568416706305248`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/mfa
  * Node Name: `http://host.docker.internal:5195/api/auth/mfa`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/mfa/
  * Node Name: `http://host.docker.internal:5195/api/auth/mfa/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/mfa/4954271714324878626
  * Node Name: `http://host.docker.internal:5195/api/auth/mfa/4954271714324878626`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/mfa/challenge
  * Node Name: `http://host.docker.internal:5195/api/auth/mfa/challenge`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/mfa/challenge/
  * Node Name: `http://host.docker.internal:5195/api/auth/mfa/challenge/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/mfa/challenge/2146943397154771088
  * Node Name: `http://host.docker.internal:5195/api/auth/mfa/challenge/2146943397154771088`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/mfa/setup
  * Node Name: `http://host.docker.internal:5195/api/auth/mfa/setup`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/mfa/setup/
  * Node Name: `http://host.docker.internal:5195/api/auth/mfa/setup/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/mfa/setup/156760209130093880
  * Node Name: `http://host.docker.internal:5195/api/auth/mfa/setup/156760209130093880`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/mfa/setup/code
  * Node Name: `http://host.docker.internal:5195/api/auth/mfa/setup/code`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/mfa/setup/code/
  * Node Name: `http://host.docker.internal:5195/api/auth/mfa/setup/code/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/mfa/setup/code/5934277854993478941
  * Node Name: `http://host.docker.internal:5195/api/auth/mfa/setup/code/5934277854993478941`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/password
  * Node Name: `http://host.docker.internal:5195/api/auth/password`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/password-link
  * Node Name: `http://host.docker.internal:5195/api/auth/password-link`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/password-link/418767524085111940
  * Node Name: `http://host.docker.internal:5195/api/auth/password-link/418767524085111940`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/password/
  * Node Name: `http://host.docker.internal:5195/api/auth/password/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/password/5549502227993224449
  * Node Name: `http://host.docker.internal:5195/api/auth/password/5549502227993224449`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/register
  * Node Name: `http://host.docker.internal:5195/api/auth/register`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/register/7217149359112628983
  * Node Name: `http://host.docker.internal:5195/api/auth/register/7217149359112628983`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/awards/10
  * Node Name: `http://host.docker.internal:5195/api/awards/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/awards/10/
  * Node Name: `http://host.docker.internal:5195/api/awards/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/awards/10/668711877061961448
  * Node Name: `http://host.docker.internal:5195/api/awards/10/668711877061961448`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/awards/10/eligible
  * Node Name: `http://host.docker.internal:5195/api/awards/10/eligible`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/awards/8348738496989577214
  * Node Name: `http://host.docker.internal:5195/api/awards/8348738496989577214`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/awards/nominations
  * Node Name: `http://host.docker.internal:5195/api/awards/nominations`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/awards/nominations/
  * Node Name: `http://host.docker.internal:5195/api/awards/nominations/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/awards/nominations/6306149451283927170
  * Node Name: `http://host.docker.internal:5195/api/awards/nominations/6306149451283927170`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benchmarks
  * Node Name: `http://host.docker.internal:5195/api/benchmarks`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benchmarks/
  * Node Name: `http://host.docker.internal:5195/api/benchmarks/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benchmarks/3075765131309438520
  * Node Name: `http://host.docker.internal:5195/api/benchmarks/3075765131309438520`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benchmarks/attrition%3Fmonths=12
  * Node Name: `http://host.docker.internal:5195/api/benchmarks/attrition (months)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benchmarks/equity%3Fby=role
  * Node Name: `http://host.docker.internal:5195/api/benchmarks/equity (by)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benchmarks/export%3Fby=site&entity_id=
  * Node Name: `http://host.docker.internal:5195/api/benchmarks/export (by,entity_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benchmarks/maps
  * Node Name: `http://host.docker.internal:5195/api/benchmarks/maps`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benchmarks/people%3Fdesignation=designation&location_id=&grade_id=
  * Node Name: `http://host.docker.internal:5195/api/benchmarks/people (designation,grade_id,location_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benchmarks/roles%3Fby=site&entity_id=
  * Node Name: `http://host.docker.internal:5195/api/benchmarks/roles (by,entity_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benchmarks/settings
  * Node Name: `http://host.docker.internal:5195/api/benchmarks/settings`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benchmarks/sites%3Fdesignation=designation
  * Node Name: `http://host.docker.internal:5195/api/benchmarks/sites (designation)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benchmarks/sources
  * Node Name: `http://host.docker.internal:5195/api/benchmarks/sources`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benchmarks/sources/10
  * Node Name: `http://host.docker.internal:5195/api/benchmarks/sources/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benchmarks/sources/10/4863735025484406703
  * Node Name: `http://host.docker.internal:5195/api/benchmarks/sources/10/4863735025484406703`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benchmarks/sources/10/rates
  * Node Name: `http://host.docker.internal:5195/api/benchmarks/sources/10/rates`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benchmarks/sources/3416896060284349731
  * Node Name: `http://host.docker.internal:5195/api/benchmarks/sources/3416896060284349731`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits
  * Node Name: `http://host.docker.internal:5195/api/benefits`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/
  * Node Name: `http://host.docker.internal:5195/api/benefits/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/1985047876790023714
  * Node Name: `http://host.docker.internal:5195/api/benefits/1985047876790023714`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/cards
  * Node Name: `http://host.docker.internal:5195/api/benefits/cards`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/cards%3Fplan_id=10
  * Node Name: `http://host.docker.internal:5195/api/benefits/cards (plan_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/cards/10
  * Node Name: `http://host.docker.internal:5195/api/benefits/cards/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/cards/10/
  * Node Name: `http://host.docker.internal:5195/api/benefits/cards/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/cards/10/5501009079132935859
  * Node Name: `http://host.docker.internal:5195/api/benefits/cards/10/5501009079132935859`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/cards/10/file
  * Node Name: `http://host.docker.internal:5195/api/benefits/cards/10/file`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/cards/4941479278250418884
  * Node Name: `http://host.docker.internal:5195/api/benefits/cards/4941479278250418884`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/changes
  * Node Name: `http://host.docker.internal:5195/api/benefits/changes`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/changes%3Fstatus=requested
  * Node Name: `http://host.docker.internal:5195/api/benefits/changes (status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/changes/10
  * Node Name: `http://host.docker.internal:5195/api/benefits/changes/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/changes/10/
  * Node Name: `http://host.docker.internal:5195/api/benefits/changes/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/changes/10/25502118368701638
  * Node Name: `http://host.docker.internal:5195/api/benefits/changes/10/25502118368701638`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/changes/864441798484982058
  * Node Name: `http://host.docker.internal:5195/api/benefits/changes/864441798484982058`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/employees
  * Node Name: `http://host.docker.internal:5195/api/benefits/employees`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/employees/
  * Node Name: `http://host.docker.internal:5195/api/benefits/employees/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/employees/10
  * Node Name: `http://host.docker.internal:5195/api/benefits/employees/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/employees/10/
  * Node Name: `http://host.docker.internal:5195/api/benefits/employees/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/employees/10/644179462539745355
  * Node Name: `http://host.docker.internal:5195/api/benefits/employees/10/644179462539745355`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/employees/10/dependants
  * Node Name: `http://host.docker.internal:5195/api/benefits/employees/10/dependants`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/employees/5060192334336862546
  * Node Name: `http://host.docker.internal:5195/api/benefits/employees/5060192334336862546`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/endorsements
  * Node Name: `http://host.docker.internal:5195/api/benefits/endorsements`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/endorsements%3Fplan_id=10&year=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/benefits/endorsements (month,plan_id,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/endorsements.xlsx%3Fplan_id=10&year=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/benefits/endorsements.xlsx (month,plan_id,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/endorsements/1473652834885978771
  * Node Name: `http://host.docker.internal:5195/api/benefits/endorsements/1473652834885978771`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/me/6865638958557343389
  * Node Name: `http://host.docker.internal:5195/api/benefits/me/6865638958557343389`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/me/changes
  * Node Name: `http://host.docker.internal:5195/api/benefits/me/changes`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/me/changes/10
  * Node Name: `http://host.docker.internal:5195/api/benefits/me/changes/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/me/changes/10/
  * Node Name: `http://host.docker.internal:5195/api/benefits/me/changes/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/me/changes/10/3438640463973238682
  * Node Name: `http://host.docker.internal:5195/api/benefits/me/changes/10/3438640463973238682`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/me/changes/1069677418057090536
  * Node Name: `http://host.docker.internal:5195/api/benefits/me/changes/1069677418057090536`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/me/dependants
  * Node Name: `http://host.docker.internal:5195/api/benefits/me/dependants`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/me/dependants/5275031887753362408
  * Node Name: `http://host.docker.internal:5195/api/benefits/me/dependants/5275031887753362408`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/members
  * Node Name: `http://host.docker.internal:5195/api/benefits/members`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/members%3Fplan_id=10
  * Node Name: `http://host.docker.internal:5195/api/benefits/members (plan_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/members/4054565123968639090
  * Node Name: `http://host.docker.internal:5195/api/benefits/members/4054565123968639090`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/plans
  * Node Name: `http://host.docker.internal:5195/api/benefits/plans`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/plans/10
  * Node Name: `http://host.docker.internal:5195/api/benefits/plans/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/plans/10/39119394471414306
  * Node Name: `http://host.docker.internal:5195/api/benefits/plans/10/39119394471414306`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/plans/10/members.xlsx%3Fon=
  * Node Name: `http://host.docker.internal:5195/api/benefits/plans/10/members.xlsx (on)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/plans/9032126926073653141
  * Node Name: `http://host.docker.internal:5195/api/benefits/plans/9032126926073653141`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/report%3Fplan_id=10&year=&month=
  * Node Name: `http://host.docker.internal:5195/api/benefits/report (month,plan_id,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/billing
  * Node Name: `http://host.docker.internal:5195/api/billing`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/billing/3914331198982266484
  * Node Name: `http://host.docker.internal:5195/api/billing/3914331198982266484`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/calendar-feeds/5428112977507384842
  * Node Name: `http://host.docker.internal:5195/api/calendar-feeds/5428112977507384842`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/candidates
  * Node Name: `http://host.docker.internal:5195/api/candidates`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/candidates%3Fstatus=&location_id=&q=&joining_from=&joining_to=
  * Node Name: `http://host.docker.internal:5195/api/candidates (joining_from,joining_to,location_id,q,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/candidates/10
  * Node Name: `http://host.docker.internal:5195/api/candidates/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/candidates/10/8684892757014556276
  * Node Name: `http://host.docker.internal:5195/api/candidates/10/8684892757014556276`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/candidates/10/appointment
  * Node Name: `http://host.docker.internal:5195/api/candidates/10/appointment`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/candidates/10/appointment/2969532281722357019
  * Node Name: `http://host.docker.internal:5195/api/candidates/10/appointment/2969532281722357019`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/candidates/10/files
  * Node Name: `http://host.docker.internal:5195/api/candidates/10/files`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/candidates/10/files/
  * Node Name: `http://host.docker.internal:5195/api/candidates/10/files/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/candidates/10/files/10
  * Node Name: `http://host.docker.internal:5195/api/candidates/10/files/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/candidates/10/files/6143416464811623614
  * Node Name: `http://host.docker.internal:5195/api/candidates/10/files/6143416464811623614`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/candidates/10/hire-check
  * Node Name: `http://host.docker.internal:5195/api/candidates/10/hire-check`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/candidates/10/preboarding
  * Node Name: `http://host.docker.internal:5195/api/candidates/10/preboarding`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/candidates/10/preboarding/5484286363960232833
  * Node Name: `http://host.docker.internal:5195/api/candidates/10/preboarding/5484286363960232833`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/candidates/10/preboarding/sections
  * Node Name: `http://host.docker.internal:5195/api/candidates/10/preboarding/sections`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/candidates/10/preboarding/sections/
  * Node Name: `http://host.docker.internal:5195/api/candidates/10/preboarding/sections/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/candidates/10/preboarding/sections/4907285808153303837
  * Node Name: `http://host.docker.internal:5195/api/candidates/10/preboarding/sections/4907285808153303837`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/candidates/10/preboarding/sections/key
  * Node Name: `http://host.docker.internal:5195/api/candidates/10/preboarding/sections/key`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/candidates/10/preboarding/sections/key/
  * Node Name: `http://host.docker.internal:5195/api/candidates/10/preboarding/sections/key/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/candidates/10/preboarding/sections/key/5755160011994045252
  * Node Name: `http://host.docker.internal:5195/api/candidates/10/preboarding/sections/key/5755160011994045252`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/candidates/8062948586128286843
  * Node Name: `http://host.docker.internal:5195/api/candidates/8062948586128286843`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/candidates/check%3Fphone=9999999999&email=zaproxy@example.com&exclude_id=
  * Node Name: `http://host.docker.internal:5195/api/candidates/check (email,exclude_id,phone)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/cloud
  * Node Name: `http://host.docker.internal:5195/api/cloud`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/cloud/
  * Node Name: `http://host.docker.internal:5195/api/cloud/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/cloud/5084153559807774638
  * Node Name: `http://host.docker.internal:5195/api/cloud/5084153559807774638`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/cloud/usage
  * Node Name: `http://host.docker.internal:5195/api/cloud/usage`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance
  * Node Name: `http://host.docker.internal:5195/api/compliance`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/
  * Node Name: `http://host.docker.internal:5195/api/compliance/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/3726450514063760791
  * Node Name: `http://host.docker.internal:5195/api/compliance/3726450514063760791`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/bank-file.csv%3Fyear=10&month=10&entity_id=
  * Node Name: `http://host.docker.internal:5195/api/compliance/bank-file.csv (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/bonus%3Ffy=10
  * Node Name: `http://host.docker.internal:5195/api/compliance/bonus (fy)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/bonus.xlsx%3Ffy=10
  * Node Name: `http://host.docker.internal:5195/api/compliance/bonus.xlsx (fy)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/calendar%3Fyear=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/compliance/calendar (month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/cash-register.xlsx%3Fyear=10&month=10&entity_id=
  * Node Name: `http://host.docker.internal:5195/api/compliance/cash-register.xlsx (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/challans
  * Node Name: `http://host.docker.internal:5195/api/compliance/challans`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/challans%3Fyear=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/compliance/challans (month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/challans/10
  * Node Name: `http://host.docker.internal:5195/api/compliance/challans/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/challans/10/59795937203560240
  * Node Name: `http://host.docker.internal:5195/api/compliance/challans/10/59795937203560240`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/challans/10/file
  * Node Name: `http://host.docker.internal:5195/api/compliance/challans/10/file`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/challans/7880585521111112608
  * Node Name: `http://host.docker.internal:5195/api/compliance/challans/7880585521111112608`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/cleartax-24q.xlsx%3Ffy_start=10&quarter=10&entity_id=&note=
  * Node Name: `http://host.docker.internal:5195/api/compliance/cleartax-24q.xlsx (entity_id,fy_start,note,quarter)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/cross-checks%3Ffy_start=10&quarter=10
  * Node Name: `http://host.docker.internal:5195/api/compliance/cross-checks (fy_start,quarter)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/cross-checks-ns%3Ffy_start=10&quarter=10
  * Node Name: `http://host.docker.internal:5195/api/compliance/cross-checks-ns (fy_start,quarter)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/deductions
  * Node Name: `http://host.docker.internal:5195/api/compliance/deductions`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/deductions%3Fyear=10&month=10&employee_id=
  * Node Name: `http://host.docker.internal:5195/api/compliance/deductions (employee_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/deductions/5409699514231594888
  * Node Name: `http://host.docker.internal:5195/api/compliance/deductions/5409699514231594888`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/due-soon%3Fdays=7
  * Node Name: `http://host.docker.internal:5195/api/compliance/due-soon (days)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/dues
  * Node Name: `http://host.docker.internal:5195/api/compliance/dues`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/dues%3Fyear=&month=&kind=&status=&entity_id=
  * Node Name: `http://host.docker.internal:5195/api/compliance/dues (entity_id,kind,month,status,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/dues/10
  * Node Name: `http://host.docker.internal:5195/api/compliance/dues/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/dues/10/
  * Node Name: `http://host.docker.internal:5195/api/compliance/dues/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/dues/10/6729069034553332767
  * Node Name: `http://host.docker.internal:5195/api/compliance/dues/10/6729069034553332767`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/dues/3023219116666373695
  * Node Name: `http://host.docker.internal:5195/api/compliance/dues/3023219116666373695`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/dues/challans
  * Node Name: `http://host.docker.internal:5195/api/compliance/dues/challans`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/dues/challans/
  * Node Name: `http://host.docker.internal:5195/api/compliance/dues/challans/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/dues/challans/10
  * Node Name: `http://host.docker.internal:5195/api/compliance/dues/challans/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/dues/challans/10/3872251513121312943
  * Node Name: `http://host.docker.internal:5195/api/compliance/dues/challans/10/3872251513121312943`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/dues/challans/10/file
  * Node Name: `http://host.docker.internal:5195/api/compliance/dues/challans/10/file`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/dues/challans/2019779286585319043
  * Node Name: `http://host.docker.internal:5195/api/compliance/dues/challans/2019779286585319043`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/dues/settings
  * Node Name: `http://host.docker.internal:5195/api/compliance/dues/settings`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/employees
  * Node Name: `http://host.docker.internal:5195/api/compliance/employees`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/employees/
  * Node Name: `http://host.docker.internal:5195/api/compliance/employees/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/employees/10
  * Node Name: `http://host.docker.internal:5195/api/compliance/employees/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/employees/10/
  * Node Name: `http://host.docker.internal:5195/api/compliance/employees/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/employees/10/7273223874242135345
  * Node Name: `http://host.docker.internal:5195/api/compliance/employees/10/7273223874242135345`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/employees/10/statutory
  * Node Name: `http://host.docker.internal:5195/api/compliance/employees/10/statutory`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/employees/6674309817405336355
  * Node Name: `http://host.docker.internal:5195/api/compliance/employees/6674309817405336355`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/esic.xlsx%3Fyear=10&month=10&entity_id=
  * Node Name: `http://host.docker.internal:5195/api/compliance/esic.xlsx (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/factory-limits%3Fyear=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/compliance/factory-limits (month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/files%3Fyear=10&month=10&entity_id=
  * Node Name: `http://host.docker.internal:5195/api/compliance/files (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/form138.txt%3Ffy_start=10&quarter=10&entity_id=&note=&previous_token=
  * Node Name: `http://host.docker.internal:5195/api/compliance/form138.txt (entity_id,fy_start,note,previous_token,quarter)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/form140.txt%3Ffy_start=10&quarter=10&entity_id=&note=&previous_token=
  * Node Name: `http://host.docker.internal:5195/api/compliance/form140.txt (entity_id,fy_start,note,previous_token,quarter)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/loans
  * Node Name: `http://host.docker.internal:5195/api/compliance/loans`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/loans%3Femployee_id=&status=
  * Node Name: `http://host.docker.internal:5195/api/compliance/loans (employee_id,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/loans/10
  * Node Name: `http://host.docker.internal:5195/api/compliance/loans/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/loans/10/
  * Node Name: `http://host.docker.internal:5195/api/compliance/loans/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/loans/10/1994718885645096884
  * Node Name: `http://host.docker.internal:5195/api/compliance/loans/10/1994718885645096884`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/loans/6206526203994966875
  * Node Name: `http://host.docker.internal:5195/api/compliance/loans/6206526203994966875`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/minimum-wages
  * Node Name: `http://host.docker.internal:5195/api/compliance/minimum-wages`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/minimum-wages/5992956036819162424
  * Node Name: `http://host.docker.internal:5195/api/compliance/minimum-wages/5992956036819162424`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/pf-ecr.txt%3Fyear=10&month=10&entity_id=
  * Node Name: `http://host.docker.internal:5195/api/compliance/pf-ecr.txt (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/pt-exemptions
  * Node Name: `http://host.docker.internal:5195/api/compliance/pt-exemptions`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/pt-exemptions%3Femployee_id=10
  * Node Name: `http://host.docker.internal:5195/api/compliance/pt-exemptions (employee_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/pt-exemptions/4122991161335247387
  * Node Name: `http://host.docker.internal:5195/api/compliance/pt-exemptions/4122991161335247387`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/pt-summary.xlsx%3Fyear=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/compliance/pt-summary.xlsx (month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/rates
  * Node Name: `http://host.docker.internal:5195/api/compliance/rates`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/rates%3Fkind=
  * Node Name: `http://host.docker.internal:5195/api/compliance/rates (kind)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/rates-review
  * Node Name: `http://host.docker.internal:5195/api/compliance/rates-review`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/rates/10
  * Node Name: `http://host.docker.internal:5195/api/compliance/rates/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/rates/10/821302572332634882
  * Node Name: `http://host.docker.internal:5195/api/compliance/rates/10/821302572332634882`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/rates/2669142185925430398
  * Node Name: `http://host.docker.internal:5195/api/compliance/rates/2669142185925430398`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/rates/states%3Fon=
  * Node Name: `http://host.docker.internal:5195/api/compliance/rates/states (on)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/registers.xlsx%3Fyear=10&month=10&entity_id=
  * Node Name: `http://host.docker.internal:5195/api/compliance/registers.xlsx (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/settlements
  * Node Name: `http://host.docker.internal:5195/api/compliance/settlements`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/settlements/10
  * Node Name: `http://host.docker.internal:5195/api/compliance/settlements/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/settlements/10.xlsx
  * Node Name: `http://host.docker.internal:5195/api/compliance/settlements/10.xlsx`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/settlements/10/
  * Node Name: `http://host.docker.internal:5195/api/compliance/settlements/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/settlements/10/6247000860204239401
  * Node Name: `http://host.docker.internal:5195/api/compliance/settlements/10/6247000860204239401`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/settlements/5238739257827440637
  * Node Name: `http://host.docker.internal:5195/api/compliance/settlements/5238739257827440637`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/tds-deductor%3Fentity_id=
  * Node Name: `http://host.docker.internal:5195/api/compliance/tds-deductor (entity_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/tds-return%3Ffy_start=10&quarter=10
  * Node Name: `http://host.docker.internal:5195/api/compliance/tds-return (fy_start,quarter)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/tds-return.xlsx%3Ffy_start=10&quarter=10&note=
  * Node Name: `http://host.docker.internal:5195/api/compliance/tds-return.xlsx (fy_start,note,quarter)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/custom-fields%3Fentity=http%253A%252F%252Fwww.google.com%252F&include_inactive=false
  * Node Name: `http://host.docker.internal:5195/api/custom-fields (entity,include_inactive)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/custom-fields/7866305709398756793
  * Node Name: `http://host.docker.internal:5195/api/custom-fields/7866305709398756793`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/departments%3Finclude_inactive=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/departments (include_inactive)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/departments/10
  * Node Name: `http://host.docker.internal:5195/api/departments/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/departments/10/701621262877297468
  * Node Name: `http://host.docker.internal:5195/api/departments/10/701621262877297468`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/departments/10/members
  * Node Name: `http://host.docker.internal:5195/api/departments/10/members`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/departments/728597388820791884
  * Node Name: `http://host.docker.internal:5195/api/departments/728597388820791884`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/departments/assign
  * Node Name: `http://host.docker.internal:5195/api/departments/assign`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/departments/assign/5766672966123461917
  * Node Name: `http://host.docker.internal:5195/api/departments/assign/5766672966123461917`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices
  * Node Name: `http://host.docker.internal:5195/api/devices`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/
  * Node Name: `http://host.docker.internal:5195/api/devices/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/6995653144083615077
  * Node Name: `http://host.docker.internal:5195/api/devices/6995653144083615077`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/biometric
  * Node Name: `http://host.docker.internal:5195/api/devices/biometric`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/biometric/707918136079586051
  * Node Name: `http://host.docker.internal:5195/api/devices/biometric/707918136079586051`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/cameras
  * Node Name: `http://host.docker.internal:5195/api/devices/cameras`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/cameras/10
  * Node Name: `http://host.docker.internal:5195/api/devices/cameras/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/cameras/10/3724815423385113237
  * Node Name: `http://host.docker.internal:5195/api/devices/cameras/10/3724815423385113237`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/cameras/10/snapshot
  * Node Name: `http://host.docker.internal:5195/api/devices/cameras/10/snapshot`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/cameras/7122652681663970583
  * Node Name: `http://host.docker.internal:5195/api/devices/cameras/7122652681663970583`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/outages%3Fday=
  * Node Name: `http://host.docker.internal:5195/api/devices/outages (day)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/servers
  * Node Name: `http://host.docker.internal:5195/api/devices/servers`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/servers/10
  * Node Name: `http://host.docker.internal:5195/api/devices/servers/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/servers/10/9189425546110788652
  * Node Name: `http://host.docker.internal:5195/api/devices/servers/10/9189425546110788652`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/servers/7004791639863443563
  * Node Name: `http://host.docker.internal:5195/api/devices/servers/7004791639863443563`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/unmatched
  * Node Name: `http://host.docker.internal:5195/api/devices/unmatched`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/unmatched%3Fstatus=open
  * Node Name: `http://host.docker.internal:5195/api/devices/unmatched (status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/unmatched/10
  * Node Name: `http://host.docker.internal:5195/api/devices/unmatched/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/unmatched/10/
  * Node Name: `http://host.docker.internal:5195/api/devices/unmatched/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/unmatched/10/1952954832601502508
  * Node Name: `http://host.docker.internal:5195/api/devices/unmatched/10/1952954832601502508`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/unmatched/10/photo
  * Node Name: `http://host.docker.internal:5195/api/devices/unmatched/10/photo`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/unmatched/7580769450908438876
  * Node Name: `http://host.docker.internal:5195/api/devices/unmatched/7580769450908438876`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/directory%3Fq=&department=&location_id=&page=&page_size=60
  * Node Name: `http://host.docker.internal:5195/api/directory (department,location_id,page,page_size,q)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/documents
  * Node Name: `http://host.docker.internal:5195/api/documents`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/documents%3Fstatus=&employee_id=&document_type=
  * Node Name: `http://host.docker.internal:5195/api/documents (document_type,employee_id,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/documents/10
  * Node Name: `http://host.docker.internal:5195/api/documents/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/documents/10/
  * Node Name: `http://host.docker.internal:5195/api/documents/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/documents/10/5813866149787580375
  * Node Name: `http://host.docker.internal:5195/api/documents/10/5813866149787580375`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/documents/10/verify
  * Node Name: `http://host.docker.internal:5195/api/documents/10/verify`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/documents/10/versions
  * Node Name: `http://host.docker.internal:5195/api/documents/10/versions`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/documents/8695554560986667793
  * Node Name: `http://host.docker.internal:5195/api/documents/8695554560986667793`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/documents/download
  * Node Name: `http://host.docker.internal:5195/api/documents/download`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/documents/download/
  * Node Name: `http://host.docker.internal:5195/api/documents/download/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/documents/download/6888354037171572690
  * Node Name: `http://host.docker.internal:5195/api/documents/download/6888354037171572690`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/documents/download/filename%3Finline=false
  * Node Name: `http://host.docker.internal:5195/api/documents/download/filename (inline)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/documents/download/filename%3Finline=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/documents/download/filename (inline)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/documents/html
  * Node Name: `http://host.docker.internal:5195/api/documents/html`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/documents/html/
  * Node Name: `http://host.docker.internal:5195/api/documents/html/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/documents/html/6632277994098682873
  * Node Name: `http://host.docker.internal:5195/api/documents/html/6632277994098682873`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/documents/html/filename
  * Node Name: `http://host.docker.internal:5195/api/documents/html/filename`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/documents/list
  * Node Name: `http://host.docker.internal:5195/api/documents/list`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/documents/list/
  * Node Name: `http://host.docker.internal:5195/api/documents/list/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/documents/list/10
  * Node Name: `http://host.docker.internal:5195/api/documents/list/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/documents/list/6936406780528451706
  * Node Name: `http://host.docker.internal:5195/api/documents/list/6936406780528451706`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/employees
  * Node Name: `http://host.docker.internal:5195/api/employees`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/employees%3Finclude_inactive=false&page=&size=50&q=&department_id=&location_id=&status=
  * Node Name: `http://host.docker.internal:5195/api/employees (department_id,include_inactive,location_id,page,q,size,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/employees/10
  * Node Name: `http://host.docker.internal:5195/api/employees/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/employees/10/3525401751030265578
  * Node Name: `http://host.docker.internal:5195/api/employees/10/3525401751030265578`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/employees/10/documents
  * Node Name: `http://host.docker.internal:5195/api/employees/10/documents`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/employees/10/documents/1504446176417423887
  * Node Name: `http://host.docker.internal:5195/api/employees/10/documents/1504446176417423887`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/employees/10/documents/download
  * Node Name: `http://host.docker.internal:5195/api/employees/10/documents/download`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/employees/10/documents/download/
  * Node Name: `http://host.docker.internal:5195/api/employees/10/documents/download/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/employees/10/documents/download/3241707279697747421
  * Node Name: `http://host.docker.internal:5195/api/employees/10/documents/download/3241707279697747421`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/employees/10/documents/download/filename
  * Node Name: `http://host.docker.internal:5195/api/employees/10/documents/download/filename`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/employees/7106183932978590629
  * Node Name: `http://host.docker.internal:5195/api/employees/7106183932978590629`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/employees/pick%3Fq=&ids=&include_inactive=false&roles=&with_phone=false&limit=20&all=false
  * Node Name: `http://host.docker.internal:5195/api/employees/pick (all,ids,include_inactive,limit,q,roles,with_phone)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/employees/pick%3Fq=&ids=&include_inactive=http%253A%252F%252Fwww.google.com%252F&roles=&with_phone=false&limit=20&all=false
  * Node Name: `http://host.docker.internal:5195/api/employees/pick (all,ids,include_inactive,limit,q,roles,with_phone)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/evidence-pack%3Fstart=&end=
  * Node Name: `http://host.docker.internal:5195/api/evidence-pack (end,start)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/exits%3Fstatus=open&kind=&q=%2522%253Bprint%2528chr%2528122%2529.chr%252897%2529.chr%2528112%2529.chr%252895%2529.chr%2528116%2529.chr%2528111%2529.chr%2528107%2529.chr%2528101%2529.chr%2528110%2529%2529%253B%2524var%253D%2522
  * Node Name: `http://host.docker.internal:5195/api/exits (kind,q,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/exits/10
  * Node Name: `http://host.docker.internal:5195/api/exits/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/exits/10/2902427359566817064
  * Node Name: `http://host.docker.internal:5195/api/exits/10/2902427359566817064`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/exits/6029234374874548821
  * Node Name: `http://host.docker.internal:5195/api/exits/6029234374874548821`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/exits/interviews
  * Node Name: `http://host.docker.internal:5195/api/exits/interviews`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/exits/interviews/4377803916737574397
  * Node Name: `http://host.docker.internal:5195/api/exits/interviews/4377803916737574397`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/exits/interviews/summary%3Fstart=&end=
  * Node Name: `http://host.docker.internal:5195/api/exits/interviews/summary (end,start)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/exits/rehire
  * Node Name: `http://host.docker.internal:5195/api/exits/rehire`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/exits/rehire/7994552930620035227
  * Node Name: `http://host.docker.internal:5195/api/exits/rehire/7994552930620035227`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/exits/settings
  * Node Name: `http://host.docker.internal:5195/api/exits/settings`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/exits/suggestions
  * Node Name: `http://host.docker.internal:5195/api/exits/suggestions`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses
  * Node Name: `http://host.docker.internal:5195/api/expenses`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/
  * Node Name: `http://host.docker.internal:5195/api/expenses/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/8023694895438503126
  * Node Name: `http://host.docker.internal:5195/api/expenses/8023694895438503126`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/claims%3Fscope=mine&status=&employee_id=
  * Node Name: `http://host.docker.internal:5195/api/expenses/claims (employee_id,scope,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/claims/10/2278096864727766862
  * Node Name: `http://host.docker.internal:5195/api/expenses/claims/10/2278096864727766862`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/claims/10/hr
  * Node Name: `http://host.docker.internal:5195/api/expenses/claims/10/hr`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/claims/10/hr/
  * Node Name: `http://host.docker.internal:5195/api/expenses/claims/10/hr/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/claims/10/hr/3026582517531849976
  * Node Name: `http://host.docker.internal:5195/api/expenses/claims/10/hr/3026582517531849976`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/claims/10/lines
  * Node Name: `http://host.docker.internal:5195/api/expenses/claims/10/lines`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/claims/10/lines/10
  * Node Name: `http://host.docker.internal:5195/api/expenses/claims/10/lines/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/claims/10/lines/10/3460513142503509917
  * Node Name: `http://host.docker.internal:5195/api/expenses/claims/10/lines/10/3460513142503509917`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/claims/10/lines/8909676384148544128
  * Node Name: `http://host.docker.internal:5195/api/expenses/claims/10/lines/8909676384148544128`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/claims/10/manager
  * Node Name: `http://host.docker.internal:5195/api/expenses/claims/10/manager`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/claims/10/manager/
  * Node Name: `http://host.docker.internal:5195/api/expenses/claims/10/manager/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/claims/10/manager/342295393582991368
  * Node Name: `http://host.docker.internal:5195/api/expenses/claims/10/manager/342295393582991368`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/claims/2376792602988641931
  * Node Name: `http://host.docker.internal:5195/api/expenses/claims/2376792602988641931`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/lines
  * Node Name: `http://host.docker.internal:5195/api/expenses/lines`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/lines/
  * Node Name: `http://host.docker.internal:5195/api/expenses/lines/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/lines/10
  * Node Name: `http://host.docker.internal:5195/api/expenses/lines/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/lines/10/
  * Node Name: `http://host.docker.internal:5195/api/expenses/lines/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/lines/10/9092055221237931581
  * Node Name: `http://host.docker.internal:5195/api/expenses/lines/10/9092055221237931581`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/lines/10/receipt
  * Node Name: `http://host.docker.internal:5195/api/expenses/lines/10/receipt`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/lines/4397412629420690540
  * Node Name: `http://host.docker.internal:5195/api/expenses/lines/4397412629420690540`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/policy%3Fentity_id=
  * Node Name: `http://host.docker.internal:5195/api/expenses/policy (entity_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/report%3Fstart=start&end=end&by=category
  * Node Name: `http://host.docker.internal:5195/api/expenses/report (by,end,start)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/travel%3Fscope=http%253A%252F%252Fwww.google.com%252F&status=
  * Node Name: `http://host.docker.internal:5195/api/expenses/travel (scope,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/travel/10
  * Node Name: `http://host.docker.internal:5195/api/expenses/travel/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/travel/10/5963986708837814225
  * Node Name: `http://host.docker.internal:5195/api/expenses/travel/10/5963986708837814225`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/travel/10/hr
  * Node Name: `http://host.docker.internal:5195/api/expenses/travel/10/hr`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/travel/10/hr/
  * Node Name: `http://host.docker.internal:5195/api/expenses/travel/10/hr/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/travel/10/hr/5288707119903308719
  * Node Name: `http://host.docker.internal:5195/api/expenses/travel/10/hr/5288707119903308719`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/travel/10/manager
  * Node Name: `http://host.docker.internal:5195/api/expenses/travel/10/manager`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/travel/10/manager/
  * Node Name: `http://host.docker.internal:5195/api/expenses/travel/10/manager/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/travel/10/manager/2485973017517384031
  * Node Name: `http://host.docker.internal:5195/api/expenses/travel/10/manager/2485973017517384031`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/travel/5691548695949181745
  * Node Name: `http://host.docker.internal:5195/api/expenses/travel/5691548695949181745`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/face
  * Node Name: `http://host.docker.internal:5195/api/face`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/face/
  * Node Name: `http://host.docker.internal:5195/api/face/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/face/9194494215681187361
  * Node Name: `http://host.docker.internal:5195/api/face/9194494215681187361`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/face/cameras
  * Node Name: `http://host.docker.internal:5195/api/face/cameras`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/face/cameras/6802793043941499200
  * Node Name: `http://host.docker.internal:5195/api/face/cameras/6802793043941499200`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/face/cameras/camera_id
  * Node Name: `http://host.docker.internal:5195/api/face/cameras/camera_id`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/face/cameras/camera_id/8006643551367144588
  * Node Name: `http://host.docker.internal:5195/api/face/cameras/camera_id/8006643551367144588`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/face/cameras/camera_id/snapshot
  * Node Name: `http://host.docker.internal:5195/api/face/cameras/camera_id/snapshot`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/face/employees
  * Node Name: `http://host.docker.internal:5195/api/face/employees`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/face/employees/
  * Node Name: `http://host.docker.internal:5195/api/face/employees/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/face/employees/10
  * Node Name: `http://host.docker.internal:5195/api/face/employees/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/face/employees/10/6862727849000864522
  * Node Name: `http://host.docker.internal:5195/api/face/employees/10/6862727849000864522`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/face/employees/8538960555805598322
  * Node Name: `http://host.docker.internal:5195/api/face/employees/8538960555805598322`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/face/link
  * Node Name: `http://host.docker.internal:5195/api/face/link`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/face/settings
  * Node Name: `http://host.docker.internal:5195/api/face/settings`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/face/status
  * Node Name: `http://host.docker.internal:5195/api/face/status`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/face/watchdog
  * Node Name: `http://host.docker.internal:5195/api/face/watchdog`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/factory
  * Node Name: `http://host.docker.internal:5195/api/factory`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/factory/
  * Node Name: `http://host.docker.internal:5195/api/factory/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/factory/5427906901759314361
  * Node Name: `http://host.docker.internal:5195/api/factory/5427906901759314361`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/factory/dashboard%3Fdate=&location_id=
  * Node Name: `http://host.docker.internal:5195/api/factory/dashboard (date,location_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feed%3Flimit=http%253A%252F%252Fwww.google.com%252F&cursor=&kind=
  * Node Name: `http://host.docker.internal:5195/api/feed (cursor,kind,limit)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feed/7207987663082216408
  * Node Name: `http://host.docker.internal:5195/api/feed/7207987663082216408`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feed/comments
  * Node Name: `http://host.docker.internal:5195/api/feed/comments`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feed/comments/
  * Node Name: `http://host.docker.internal:5195/api/feed/comments/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feed/comments/10
  * Node Name: `http://host.docker.internal:5195/api/feed/comments/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feed/comments/10/265809294806776346
  * Node Name: `http://host.docker.internal:5195/api/feed/comments/10/265809294806776346`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feed/comments/1471761505611280193
  * Node Name: `http://host.docker.internal:5195/api/feed/comments/1471761505611280193`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feed/me
  * Node Name: `http://host.docker.internal:5195/api/feed/me`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feed/me/
  * Node Name: `http://host.docker.internal:5195/api/feed/me/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feed/me/7406566225793669262
  * Node Name: `http://host.docker.internal:5195/api/feed/me/7406566225793669262`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feed/posts
  * Node Name: `http://host.docker.internal:5195/api/feed/posts`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feed/posts/
  * Node Name: `http://host.docker.internal:5195/api/feed/posts/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feed/posts/10
  * Node Name: `http://host.docker.internal:5195/api/feed/posts/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feed/posts/10/3691891010180655051
  * Node Name: `http://host.docker.internal:5195/api/feed/posts/10/3691891010180655051`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feed/posts/10/comments
  * Node Name: `http://host.docker.internal:5195/api/feed/posts/10/comments`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feed/posts/10/image
  * Node Name: `http://host.docker.internal:5195/api/feed/posts/10/image`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feed/posts/10/reactions
  * Node Name: `http://host.docker.internal:5195/api/feed/posts/10/reactions`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feed/posts/10/reactions/6351418332943682442
  * Node Name: `http://host.docker.internal:5195/api/feed/posts/10/reactions/6351418332943682442`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feed/posts/10/reads
  * Node Name: `http://host.docker.internal:5195/api/feed/posts/10/reads`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feed/posts/7632792098208783738
  * Node Name: `http://host.docker.internal:5195/api/feed/posts/7632792098208783738`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feedback
  * Node Name: `http://host.docker.internal:5195/api/feedback`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feedback/10
  * Node Name: `http://host.docker.internal:5195/api/feedback/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feedback/10/
  * Node Name: `http://host.docker.internal:5195/api/feedback/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feedback/10/2432337872118764034
  * Node Name: `http://host.docker.internal:5195/api/feedback/10/2432337872118764034`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feedback/695307858586791757
  * Node Name: `http://host.docker.internal:5195/api/feedback/695307858586791757`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feedback/employee
  * Node Name: `http://host.docker.internal:5195/api/feedback/employee`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feedback/employee/
  * Node Name: `http://host.docker.internal:5195/api/feedback/employee/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feedback/feed%3Flimit=50&before_id=
  * Node Name: `http://host.docker.internal:5195/api/feedback/feed (before_id,limit)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feedback/requests/10
  * Node Name: `http://host.docker.internal:5195/api/feedback/requests/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feedback/requests/10/2692104745785253592
  * Node Name: `http://host.docker.internal:5195/api/feedback/requests/10/2692104745785253592`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feedback/requests/6519406562315121513
  * Node Name: `http://host.docker.internal:5195/api/feedback/requests/6519406562315121513`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field
  * Node Name: `http://host.docker.internal:5195/api/field`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/
  * Node Name: `http://host.docker.internal:5195/api/field/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/5031646590443843679
  * Node Name: `http://host.docker.internal:5195/api/field/5031646590443843679`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/alerts
  * Node Name: `http://host.docker.internal:5195/api/field/alerts`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/alerts%3Fday=&employee_id=&kind=&unseen=false
  * Node Name: `http://host.docker.internal:5195/api/field/alerts (day,employee_id,kind,unseen)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/alerts/10
  * Node Name: `http://host.docker.internal:5195/api/field/alerts/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/alerts/10/
  * Node Name: `http://host.docker.internal:5195/api/field/alerts/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/alerts/10/6266875206883635621
  * Node Name: `http://host.docker.internal:5195/api/field/alerts/10/6266875206883635621`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/alerts/97947793665869916
  * Node Name: `http://host.docker.internal:5195/api/field/alerts/97947793665869916`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/consent
  * Node Name: `http://host.docker.internal:5195/api/field/consent`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/consent/3049418069491699356
  * Node Name: `http://host.docker.internal:5195/api/field/consent/3049418069491699356`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/day%3Femployee_id=&day=
  * Node Name: `http://host.docker.internal:5195/api/field/day (day,employee_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/live%3Frefresh=false
  * Node Name: `http://host.docker.internal:5195/api/field/live (refresh)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/live%3Frefresh=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/field/live (refresh)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/mileage%3Fday=
  * Node Name: `http://host.docker.internal:5195/api/field/mileage (day)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/places
  * Node Name: `http://host.docker.internal:5195/api/field/places`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/places%3Fq=q&lat=&lng=&all=false
  * Node Name: `http://host.docker.internal:5195/api/field/places (all,lat,lng,q)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/places/75758401618488734
  * Node Name: `http://host.docker.internal:5195/api/field/places/75758401618488734`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/points
  * Node Name: `http://host.docker.internal:5195/api/field/points`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/points/6844919894726793930
  * Node Name: `http://host.docker.internal:5195/api/field/points/6844919894726793930`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/staff
  * Node Name: `http://host.docker.internal:5195/api/field/staff`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/staff/8617742930065861693
  * Node Name: `http://host.docker.internal:5195/api/field/staff/8617742930065861693`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/team
  * Node Name: `http://host.docker.internal:5195/api/field/team`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/tracking
  * Node Name: `http://host.docker.internal:5195/api/field/tracking`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/tracking/
  * Node Name: `http://host.docker.internal:5195/api/field/tracking/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/tracking/1184912148871704640
  * Node Name: `http://host.docker.internal:5195/api/field/tracking/1184912148871704640`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/visits
  * Node Name: `http://host.docker.internal:5195/api/field/visits`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/visits%3Fstart=&end=&employee_id=
  * Node Name: `http://host.docker.internal:5195/api/field/visits (employee_id,end,start)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/visits.xlsx%3Fstart=&end=&employee_id=
  * Node Name: `http://host.docker.internal:5195/api/field/visits.xlsx (employee_id,end,start)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/visits/10
  * Node Name: `http://host.docker.internal:5195/api/field/visits/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/visits/10/
  * Node Name: `http://host.docker.internal:5195/api/field/visits/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/visits/10/688110608761644699
  * Node Name: `http://host.docker.internal:5195/api/field/visits/10/688110608761644699`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/visits/10/photo
  * Node Name: `http://host.docker.internal:5195/api/field/visits/10/photo`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/visits/5456458404587811335
  * Node Name: `http://host.docker.internal:5195/api/field/visits/5456458404587811335`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/zones
  * Node Name: `http://host.docker.internal:5195/api/field/zones`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/zones/3704026620970694444
  * Node Name: `http://host.docker.internal:5195/api/field/zones/3704026620970694444`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate
  * Node Name: `http://host.docker.internal:5195/api/gate`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/
  * Node Name: `http://host.docker.internal:5195/api/gate/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/1291311364519724780
  * Node Name: `http://host.docker.internal:5195/api/gate/1291311364519724780`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/desk%3Flocation_id=
  * Node Name: `http://host.docker.internal:5195/api/gate/desk (location_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/hosts%3Fq=q
  * Node Name: `http://host.docker.internal:5195/api/gate/hosts (q)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/inside%3Flocation_id=
  * Node Name: `http://host.docker.internal:5195/api/gate/inside (location_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/material
  * Node Name: `http://host.docker.internal:5195/api/gate/material`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/material/10
  * Node Name: `http://host.docker.internal:5195/api/gate/material/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/material/10/
  * Node Name: `http://host.docker.internal:5195/api/gate/material/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/material/10/5795123607806208611
  * Node Name: `http://host.docker.internal:5195/api/gate/material/10/5795123607806208611`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/material/5062801626958504651
  * Node Name: `http://host.docker.internal:5195/api/gate/material/5062801626958504651`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/passes
  * Node Name: `http://host.docker.internal:5195/api/gate/passes`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/passes/10
  * Node Name: `http://host.docker.internal:5195/api/gate/passes/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/passes/10/
  * Node Name: `http://host.docker.internal:5195/api/gate/passes/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/passes/10/5379948161772783297
  * Node Name: `http://host.docker.internal:5195/api/gate/passes/10/5379948161772783297`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/passes/6514608927436723144
  * Node Name: `http://host.docker.internal:5195/api/gate/passes/6514608927436723144`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/records%3Fkind=passes&start=&end=&location_id=&status=&over=false
  * Node Name: `http://host.docker.internal:5195/api/gate/records (end,kind,location_id,over,start,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/report%3Fyear=10&month=10&location_id=
  * Node Name: `http://host.docker.internal:5195/api/gate/report (location_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/staff
  * Node Name: `http://host.docker.internal:5195/api/gate/staff`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/staff/5277019389714597463
  * Node Name: `http://host.docker.internal:5195/api/gate/staff/5277019389714597463`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/visitors
  * Node Name: `http://host.docker.internal:5195/api/gate/visitors`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/visitors/10
  * Node Name: `http://host.docker.internal:5195/api/gate/visitors/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/visitors/10/
  * Node Name: `http://host.docker.internal:5195/api/gate/visitors/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/visitors/10/1723557267142602167
  * Node Name: `http://host.docker.internal:5195/api/gate/visitors/10/1723557267142602167`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/visitors/10/photo
  * Node Name: `http://host.docker.internal:5195/api/gate/visitors/10/photo`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/visitors/4136030173305058506
  * Node Name: `http://host.docker.internal:5195/api/gate/visitors/4136030173305058506`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/goals
  * Node Name: `http://host.docker.internal:5195/api/goals`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/goals%3Femployee_id=&category=&status=
  * Node Name: `http://host.docker.internal:5195/api/goals (category,employee_id,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/goals/10
  * Node Name: `http://host.docker.internal:5195/api/goals/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/goals/10/6787103280220000299
  * Node Name: `http://host.docker.internal:5195/api/goals/10/6787103280220000299`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/goals/2184769063683344823
  * Node Name: `http://host.docker.internal:5195/api/goals/2184769063683344823`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/goals/team
  * Node Name: `http://host.docker.internal:5195/api/goals/team`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf
  * Node Name: `http://host.docker.internal:5195/api/gulf`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/
  * Node Name: `http://host.docker.internal:5195/api/gulf/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/3562166238811669525
  * Node Name: `http://host.docker.internal:5195/api/gulf/3562166238811669525`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/allowances
  * Node Name: `http://host.docker.internal:5195/api/gulf/allowances`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/allowances/
  * Node Name: `http://host.docker.internal:5195/api/gulf/allowances/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/allowances/4067960904598197282
  * Node Name: `http://host.docker.internal:5195/api/gulf/allowances/4067960904598197282`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/bank-file%3Fentity_id=10&year=10&month=10&layout_id=&value_date=
  * Node Name: `http://host.docker.internal:5195/api/gulf/bank-file (entity_id,layout_id,month,value_date,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/bank-file-settings%3Fentity_id=10
  * Node Name: `http://host.docker.internal:5195/api/gulf/bank-file-settings (entity_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/bank-salary.csv%3Fentity_id=10&year=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/gulf/bank-salary.csv (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/contributions.xlsx%3Fentity_id=10&year=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/gulf/contributions.xlsx (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/employees
  * Node Name: `http://host.docker.internal:5195/api/gulf/employees`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/employees/
  * Node Name: `http://host.docker.internal:5195/api/gulf/employees/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/employees/10
  * Node Name: `http://host.docker.internal:5195/api/gulf/employees/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/employees/10/
  * Node Name: `http://host.docker.internal:5195/api/gulf/employees/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/employees/10/4383651412707678888
  * Node Name: `http://host.docker.internal:5195/api/gulf/employees/10/4383651412707678888`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/employees/10/allowances
  * Node Name: `http://host.docker.internal:5195/api/gulf/employees/10/allowances`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/employees/2594033011221503251
  * Node Name: `http://host.docker.internal:5195/api/gulf/employees/2594033011221503251`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/files%3Fyear=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/gulf/files (month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/gosi.xlsx%3Fentity_id=10&year=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/gulf/gosi.xlsx (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/mudad.xlsx%3Fentity_id=10&year=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/gulf/mudad.xlsx (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/oman-sif%3Fentity_id=10&year=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/gulf/oman-sif (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/qatar-sif%3Fentity_id=10&year=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/gulf/qatar-sif (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/wps-sif%3Fentity_id=10&year=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/gulf/wps-sif (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/health/2646687649272957732
  * Node Name: `http://host.docker.internal:5195/api/health/2646687649272957732`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/health/details
  * Node Name: `http://host.docker.internal:5195/api/health/details`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help
  * Node Name: `http://host.docker.internal:5195/api/help`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/
  * Node Name: `http://host.docker.internal:5195/api/help/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/5073529872059835957
  * Node Name: `http://host.docker.internal:5195/api/help/5073529872059835957`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/admin
  * Node Name: `http://host.docker.internal:5195/api/help/admin`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/admin/
  * Node Name: `http://host.docker.internal:5195/api/help/admin/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/admin/6802733626398466267
  * Node Name: `http://host.docker.internal:5195/api/help/admin/6802733626398466267`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/admin/categories
  * Node Name: `http://host.docker.internal:5195/api/help/admin/categories`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/admin/categories/3410104955595863539
  * Node Name: `http://host.docker.internal:5195/api/help/admin/categories/3410104955595863539`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/articles%3Fq=&all=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/help/articles (all,q)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/articles/10
  * Node Name: `http://host.docker.internal:5195/api/help/articles/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/articles/10/8819542755569897380
  * Node Name: `http://host.docker.internal:5195/api/help/articles/10/8819542755569897380`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/articles/1084106914835551044
  * Node Name: `http://host.docker.internal:5195/api/help/articles/1084106914835551044`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/committee
  * Node Name: `http://host.docker.internal:5195/api/help/committee`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/committee/4504465685238737595
  * Node Name: `http://host.docker.internal:5195/api/help/committee/4504465685238737595`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/files
  * Node Name: `http://host.docker.internal:5195/api/help/files`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/files/
  * Node Name: `http://host.docker.internal:5195/api/help/files/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/files/10
  * Node Name: `http://host.docker.internal:5195/api/help/files/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/files/10/
  * Node Name: `http://host.docker.internal:5195/api/help/files/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/files/10/10
  * Node Name: `http://host.docker.internal:5195/api/help/files/10/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/files/10/6730109414788502533
  * Node Name: `http://host.docker.internal:5195/api/help/files/10/6730109414788502533`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/files/2457651738504585199
  * Node Name: `http://host.docker.internal:5195/api/help/files/2457651738504585199`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/report%3Fstart=start&end=end
  * Node Name: `http://host.docker.internal:5195/api/help/report (end,start)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/settings
  * Node Name: `http://host.docker.internal:5195/api/help/settings`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/tickets%3Fscope=mine&status=&category_id=&assigned=any&breaching=false
  * Node Name: `http://host.docker.internal:5195/api/help/tickets (assigned,breaching,category_id,scope,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/tickets/10
  * Node Name: `http://host.docker.internal:5195/api/help/tickets/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/tickets/10/385519711674025687
  * Node Name: `http://host.docker.internal:5195/api/help/tickets/10/385519711674025687`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/tickets/1488014900306717407
  * Node Name: `http://host.docker.internal:5195/api/help/tickets/1488014900306717407`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/hiring
  * Node Name: `http://host.docker.internal:5195/api/hiring`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/hiring/
  * Node Name: `http://host.docker.internal:5195/api/hiring/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/hiring/1196486033563561445
  * Node Name: `http://host.docker.internal:5195/api/hiring/1196486033563561445`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/hiring/code-series
  * Node Name: `http://host.docker.internal:5195/api/hiring/code-series`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/hiring/code-series/6829417897820283638
  * Node Name: `http://host.docker.internal:5195/api/hiring/code-series/6829417897820283638`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/hiring/seal%3Fentity_id=
  * Node Name: `http://host.docker.internal:5195/api/hiring/seal (entity_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/hiring/tasks
  * Node Name: `http://host.docker.internal:5195/api/hiring/tasks`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/hiring/tasks/
  * Node Name: `http://host.docker.internal:5195/api/hiring/tasks/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/hiring/tasks/10
  * Node Name: `http://host.docker.internal:5195/api/hiring/tasks/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/hiring/tasks/10/
  * Node Name: `http://host.docker.internal:5195/api/hiring/tasks/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/hiring/tasks/10/1431047716365291657
  * Node Name: `http://host.docker.internal:5195/api/hiring/tasks/10/1431047716365291657`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/hiring/tasks/1424117389838889191
  * Node Name: `http://host.docker.internal:5195/api/hiring/tasks/1424117389838889191`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/holidays
  * Node Name: `http://host.docker.internal:5195/api/holidays`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/holidays%3Fyear=10
  * Node Name: `http://host.docker.internal:5195/api/holidays (year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/holidays/4164747831248075624
  * Node Name: `http://host.docker.internal:5195/api/holidays/4164747831248075624`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/hr-access-roles
  * Node Name: `http://host.docker.internal:5195/api/hr-access-roles`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/hr-access-roles/10
  * Node Name: `http://host.docker.internal:5195/api/hr-access-roles/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/hr-access-roles/983342320301355716
  * Node Name: `http://host.docker.internal:5195/api/hr-access-roles/983342320301355716`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/hr-access-roles/catalogue
  * Node Name: `http://host.docker.internal:5195/api/hr-access-roles/catalogue`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/hr-access-roles/options
  * Node Name: `http://host.docker.internal:5195/api/hr-access-roles/options`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/hr-policies%3Fcategory=&search=ZAP&active_only=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/hr-policies (active_only,category,search)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/hr-policies/5954963303849967410
  * Node Name: `http://host.docker.internal:5195/api/hr-policies/5954963303849967410`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/iclock/
  * Node Name: `http://host.docker.internal:5195/api/iclock/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/iclock/5950873190775204526
  * Node Name: `http://host.docker.internal:5195/api/iclock/5950873190775204526`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/iclock/cdata%3FSN=
  * Node Name: `http://host.docker.internal:5195/api/iclock/cdata (SN)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `400`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/imports
  * Node Name: `http://host.docker.internal:5195/api/imports`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/imports/
  * Node Name: `http://host.docker.internal:5195/api/imports/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/imports/8290687582664019206
  * Node Name: `http://host.docker.internal:5195/api/imports/8290687582664019206`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/imports/batches
  * Node Name: `http://host.docker.internal:5195/api/imports/batches`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/imports/batches/10
  * Node Name: `http://host.docker.internal:5195/api/imports/batches/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/imports/batches/10/8644717816244979004
  * Node Name: `http://host.docker.internal:5195/api/imports/batches/10/8644717816244979004`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/imports/batches/10/credentials.xlsx
  * Node Name: `http://host.docker.internal:5195/api/imports/batches/10/credentials.xlsx`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/imports/batches/7003055960852259856
  * Node Name: `http://host.docker.internal:5195/api/imports/batches/7003055960852259856`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/imports/kind
  * Node Name: `http://host.docker.internal:5195/api/imports/kind`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/imports/kind/2853422800459925060
  * Node Name: `http://host.docker.internal:5195/api/imports/kind/2853422800459925060`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/imports/kind/template.xlsx
  * Node Name: `http://host.docker.internal:5195/api/imports/kind/template.xlsx`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/imports/kinds
  * Node Name: `http://host.docker.internal:5195/api/imports/kinds`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/inbox/6735295671172991676
  * Node Name: `http://host.docker.internal:5195/api/inbox/6735295671172991676`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations
  * Node Name: `http://host.docker.internal:5195/api/integrations`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/
  * Node Name: `http://host.docker.internal:5195/api/integrations/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/2196336442495939876
  * Node Name: `http://host.docker.internal:5195/api/integrations/2196336442495939876`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/accounting
  * Node Name: `http://host.docker.internal:5195/api/integrations/accounting`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/api-keys
  * Node Name: `http://host.docker.internal:5195/api/integrations/api-keys`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/api-keys/5636797539092744546
  * Node Name: `http://host.docker.internal:5195/api/integrations/api-keys/5636797539092744546`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/1886791365645208362
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/1886791365645208362`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/accounts
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/accounts`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/claims%3Fentity_id=10&year=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/claims (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/runs
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/runs`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/7502535550590578380
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/7502535550590578380`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/chat-channels
  * Node Name: `http://host.docker.internal:5195/api/integrations/chat-channels`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/chat-channels/10
  * Node Name: `http://host.docker.internal:5195/api/integrations/chat-channels/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/chat-channels/10/7349001090822252459
  * Node Name: `http://host.docker.internal:5195/api/integrations/chat-channels/10/7349001090822252459`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/chat-channels/371229057672556898
  * Node Name: `http://host.docker.internal:5195/api/integrations/chat-channels/371229057672556898`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/journal%3Fentity_id=10&year=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/integrations/journal (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/journal.csv%3Fentity_id=10&year=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/integrations/journal.csv (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/journal.xml%3Fentity_id=10&year=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/integrations/journal.xml (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/webhook-events
  * Node Name: `http://host.docker.internal:5195/api/integrations/webhook-events`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/webhooks
  * Node Name: `http://host.docker.internal:5195/api/integrations/webhooks`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/webhooks/10
  * Node Name: `http://host.docker.internal:5195/api/integrations/webhooks/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/webhooks/10/2424302909418809853
  * Node Name: `http://host.docker.internal:5195/api/integrations/webhooks/10/2424302909418809853`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/webhooks/10/deliveries
  * Node Name: `http://host.docker.internal:5195/api/integrations/webhooks/10/deliveries`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/webhooks/703337495826647011
  * Node Name: `http://host.docker.internal:5195/api/integrations/webhooks/703337495826647011`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/internships
  * Node Name: `http://host.docker.internal:5195/api/internships`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/internships%3Fstatus=open&track=&ending_days=
  * Node Name: `http://host.docker.internal:5195/api/internships (ending_days,status,track)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/internships/10
  * Node Name: `http://host.docker.internal:5195/api/internships/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/internships/10/4790125102405416726
  * Node Name: `http://host.docker.internal:5195/api/internships/10/4790125102405416726`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/internships/1476592032408586037
  * Node Name: `http://host.docker.internal:5195/api/internships/1476592032408586037`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/internships/apprentice-seats
  * Node Name: `http://host.docker.internal:5195/api/internships/apprentice-seats`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/internships/apprentice-seats/1153280502939582062
  * Node Name: `http://host.docker.internal:5195/api/internships/apprentice-seats/1153280502939582062`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/internships/reviews
  * Node Name: `http://host.docker.internal:5195/api/internships/reviews`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/internships/reviews/8633950190497463486
  * Node Name: `http://host.docker.internal:5195/api/internships/reviews/8633950190497463486`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/internships/rules
  * Node Name: `http://host.docker.internal:5195/api/internships/rules`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/internships/rules/10
  * Node Name: `http://host.docker.internal:5195/api/internships/rules/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/internships/rules/2263561821668509830
  * Node Name: `http://host.docker.internal:5195/api/internships/rules/2263561821668509830`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/job-changes
  * Node Name: `http://host.docker.internal:5195/api/job-changes`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/job-changes%3Fstatus=pending&employee_id=
  * Node Name: `http://host.docker.internal:5195/api/job-changes (employee_id,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/job-changes/10
  * Node Name: `http://host.docker.internal:5195/api/job-changes/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/job-changes/10/6131658345741944111
  * Node Name: `http://host.docker.internal:5195/api/job-changes/10/6131658345741944111`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/job-changes/2118672235101901582
  * Node Name: `http://host.docker.internal:5195/api/job-changes/2118672235101901582`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/job-changes/employee
  * Node Name: `http://host.docker.internal:5195/api/job-changes/employee`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/job-changes/employee/10
  * Node Name: `http://host.docker.internal:5195/api/job-changes/employee/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/job-changes/employee/7110710247238760874
  * Node Name: `http://host.docker.internal:5195/api/job-changes/employee/7110710247238760874`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/job-changes/options
  * Node Name: `http://host.docker.internal:5195/api/job-changes/options`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys%3Fkind=&status=active&employee_id=&q=
  * Node Name: `http://host.docker.internal:5195/api/journeys (employee_id,kind,q,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys/10
  * Node Name: `http://host.docker.internal:5195/api/journeys/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys/10/1347665471430087491
  * Node Name: `http://host.docker.internal:5195/api/journeys/10/1347665471430087491`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys/3020853813631496920
  * Node Name: `http://host.docker.internal:5195/api/journeys/3020853813631496920`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys/owners
  * Node Name: `http://host.docker.internal:5195/api/journeys/owners`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys/tasks
  * Node Name: `http://host.docker.internal:5195/api/journeys/tasks`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys/tasks/10
  * Node Name: `http://host.docker.internal:5195/api/journeys/tasks/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys/tasks/10/
  * Node Name: `http://host.docker.internal:5195/api/journeys/tasks/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys/tasks/10/3416272234709388729
  * Node Name: `http://host.docker.internal:5195/api/journeys/tasks/10/3416272234709388729`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys/tasks/10/file
  * Node Name: `http://host.docker.internal:5195/api/journeys/tasks/10/file`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys/tasks/5128349137708143713
  * Node Name: `http://host.docker.internal:5195/api/journeys/tasks/5128349137708143713`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys/templates
  * Node Name: `http://host.docker.internal:5195/api/journeys/templates`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys/templates%3Fkind=
  * Node Name: `http://host.docker.internal:5195/api/journeys/templates (kind)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys/templates/10
  * Node Name: `http://host.docker.internal:5195/api/journeys/templates/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys/templates/10/3760947184832060363
  * Node Name: `http://host.docker.internal:5195/api/journeys/templates/10/3760947184832060363`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys/templates/10/preview%3Femployee_id=10&anchor_date=
  * Node Name: `http://host.docker.internal:5195/api/journeys/templates/10/preview (anchor_date,employee_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys/templates/6688764008151426216
  * Node Name: `http://host.docker.internal:5195/api/journeys/templates/6688764008151426216`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/kiosk
  * Node Name: `http://host.docker.internal:5195/api/kiosk`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/kiosk/
  * Node Name: `http://host.docker.internal:5195/api/kiosk/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/kiosk/7672298402229632177
  * Node Name: `http://host.docker.internal:5195/api/kiosk/7672298402229632177`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/kiosk/me
  * Node Name: `http://host.docker.internal:5195/api/kiosk/me`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/kiosks
  * Node Name: `http://host.docker.internal:5195/api/kiosks`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/kiosks/10
  * Node Name: `http://host.docker.internal:5195/api/kiosks/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/kiosks/10/6872874752248232810
  * Node Name: `http://host.docker.internal:5195/api/kiosks/10/6872874752248232810`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/kiosks/4035971801120819167
  * Node Name: `http://host.docker.internal:5195/api/kiosks/4035971801120819167`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning
  * Node Name: `http://host.docker.internal:5195/api/learning`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/
  * Node Name: `http://host.docker.internal:5195/api/learning/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/952798828197917147
  * Node Name: `http://host.docker.internal:5195/api/learning/952798828197917147`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin
  * Node Name: `http://host.docker.internal:5195/api/learning/admin`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/6349172252546342870
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/6349172252546342870`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/assignments
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/assignments`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/assignments%3Fcourse_id=&status=&location_id=&q=
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/assignments (course_id,location_id,q,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/assignments/10
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/assignments/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/assignments/10/
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/assignments/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/assignments/10/9136757465281452282
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/assignments/10/9136757465281452282`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/assignments/6771491415885616594
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/assignments/6771491415885616594`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/certificates
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/certificates`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/certificates/
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/certificates/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/certificates/5968148063349063179
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/certificates/5968148063349063179`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/certificates/number
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/certificates/number`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/courses
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/courses`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/courses/10
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/courses/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/courses/5019838406284268379
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/courses/5019838406284268379`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/items
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/items`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/items/
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/items/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/items/10
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/items/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/items/10/
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/items/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/items/10/4131931935191894401
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/items/10/4131931935191894401`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/items/2088356781450157305
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/items/2088356781450157305`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/meta
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/meta`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/report
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/report`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/report/5586777530612383626
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/report/5586777530612383626`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/report/export
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/report/export`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/rules
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/rules`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/rules/4212560202693741400
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/rules/4212560202693741400`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/sessions
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/sessions`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/sessions/10
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/sessions/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/sessions/10/3025828034132355521
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/sessions/10/3025828034132355521`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/sessions/7075011109990221951
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/sessions/7075011109990221951`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/assignments
  * Node Name: `http://host.docker.internal:5195/api/learning/assignments`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/assignments/
  * Node Name: `http://host.docker.internal:5195/api/learning/assignments/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/assignments/10
  * Node Name: `http://host.docker.internal:5195/api/learning/assignments/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/assignments/10%3Flang=en
  * Node Name: `http://host.docker.internal:5195/api/learning/assignments/10 (lang)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/assignments/10/1166130912209380684
  * Node Name: `http://host.docker.internal:5195/api/learning/assignments/10/1166130912209380684`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/assignments/10/certificate.pdf%3Flang=en
  * Node Name: `http://host.docker.internal:5195/api/learning/assignments/10/certificate.pdf (lang)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/assignments/466350355956052557
  * Node Name: `http://host.docker.internal:5195/api/learning/assignments/466350355956052557`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/courses
  * Node Name: `http://host.docker.internal:5195/api/learning/courses`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/items
  * Node Name: `http://host.docker.internal:5195/api/learning/items`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/items/
  * Node Name: `http://host.docker.internal:5195/api/learning/items/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/items/10
  * Node Name: `http://host.docker.internal:5195/api/learning/items/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/items/10/
  * Node Name: `http://host.docker.internal:5195/api/learning/items/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/items/10/6607479255354182424
  * Node Name: `http://host.docker.internal:5195/api/learning/items/10/6607479255354182424`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/items/10/file%3Flang=en
  * Node Name: `http://host.docker.internal:5195/api/learning/items/10/file (lang)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/items/1787283438919119754
  * Node Name: `http://host.docker.internal:5195/api/learning/items/1787283438919119754`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/me/8482960644909539925
  * Node Name: `http://host.docker.internal:5195/api/learning/me/8482960644909539925`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/sessions
  * Node Name: `http://host.docker.internal:5195/api/learning/sessions`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/sessions/
  * Node Name: `http://host.docker.internal:5195/api/learning/sessions/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/sessions/10
  * Node Name: `http://host.docker.internal:5195/api/learning/sessions/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/sessions/10/7610023594252950279
  * Node Name: `http://host.docker.internal:5195/api/learning/sessions/10/7610023594252950279`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/sessions/10/sheet.pdf
  * Node Name: `http://host.docker.internal:5195/api/learning/sessions/10/sheet.pdf`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/sessions/8731162585323166331
  * Node Name: `http://host.docker.internal:5195/api/learning/sessions/8731162585323166331`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/leaves
  * Node Name: `http://host.docker.internal:5195/api/leaves`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/leaves/
  * Node Name: `http://host.docker.internal:5195/api/leaves/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/leaves/10
  * Node Name: `http://host.docker.internal:5195/api/leaves/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/leaves/10/
  * Node Name: `http://host.docker.internal:5195/api/leaves/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/leaves/10/1566315053299554709
  * Node Name: `http://host.docker.internal:5195/api/leaves/10/1566315053299554709`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/leaves/2500119437109039098
  * Node Name: `http://host.docker.internal:5195/api/leaves/2500119437109039098`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/leaves/balance
  * Node Name: `http://host.docker.internal:5195/api/leaves/balance`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/leaves/balance/
  * Node Name: `http://host.docker.internal:5195/api/leaves/balance/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/leaves/balance/10
  * Node Name: `http://host.docker.internal:5195/api/leaves/balance/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/leaves/balance/8476435971647932711
  * Node Name: `http://host.docker.internal:5195/api/leaves/balance/8476435971647932711`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/leaves/comp-off/10
  * Node Name: `http://host.docker.internal:5195/api/leaves/comp-off/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/leaves/comp-off/10/
  * Node Name: `http://host.docker.internal:5195/api/leaves/comp-off/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/leaves/comp-off/10/3503970606658260898
  * Node Name: `http://host.docker.internal:5195/api/leaves/comp-off/10/3503970606658260898`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/leaves/comp-off/6598300926619514134
  * Node Name: `http://host.docker.internal:5195/api/leaves/comp-off/6598300926619514134`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/leaves/extras
  * Node Name: `http://host.docker.internal:5195/api/leaves/extras`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/leaves/extras/
  * Node Name: `http://host.docker.internal:5195/api/leaves/extras/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/leaves/extras/10
  * Node Name: `http://host.docker.internal:5195/api/leaves/extras/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/leaves/extras/6454939994642555135
  * Node Name: `http://host.docker.internal:5195/api/leaves/extras/6454939994642555135`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/leaves/history
  * Node Name: `http://host.docker.internal:5195/api/leaves/history`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/leaves/history/
  * Node Name: `http://host.docker.internal:5195/api/leaves/history/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/leaves/history/10
  * Node Name: `http://host.docker.internal:5195/api/leaves/history/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/leaves/history/8767642227095355390
  * Node Name: `http://host.docker.internal:5195/api/leaves/history/8767642227095355390`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/leaves/pending
  * Node Name: `http://host.docker.internal:5195/api/leaves/pending`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/llm
  * Node Name: `http://host.docker.internal:5195/api/llm`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/llm/
  * Node Name: `http://host.docker.internal:5195/api/llm/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/llm/5730434944925984310
  * Node Name: `http://host.docker.internal:5195/api/llm/5730434944925984310`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/llm/actions
  * Node Name: `http://host.docker.internal:5195/api/llm/actions`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/llm/actions/
  * Node Name: `http://host.docker.internal:5195/api/llm/actions/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/llm/actions/2850108713607988321
  * Node Name: `http://host.docker.internal:5195/api/llm/actions/2850108713607988321`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/llm/actions/action_id
  * Node Name: `http://host.docker.internal:5195/api/llm/actions/action_id`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/llm/actions/action_id/
  * Node Name: `http://host.docker.internal:5195/api/llm/actions/action_id/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/llm/actions/action_id/5019165582831035495
  * Node Name: `http://host.docker.internal:5195/api/llm/actions/action_id/5019165582831035495`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/llm/query
  * Node Name: `http://host.docker.internal:5195/api/llm/query`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/llm/query/3129414446961581303
  * Node Name: `http://host.docker.internal:5195/api/llm/query/3129414446961581303`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/llm/traces
  * Node Name: `http://host.docker.internal:5195/api/llm/traces`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/llm/traces/
  * Node Name: `http://host.docker.internal:5195/api/llm/traces/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/llm/traces/7552910853366635023
  * Node Name: `http://host.docker.internal:5195/api/llm/traces/7552910853366635023`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/llm/traces/trace_id
  * Node Name: `http://host.docker.internal:5195/api/llm/traces/trace_id`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/llm/traces/trace_id/
  * Node Name: `http://host.docker.internal:5195/api/llm/traces/trace_id/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/llm/traces/trace_id/7637212908285291442
  * Node Name: `http://host.docker.internal:5195/api/llm/traces/trace_id/7637212908285291442`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/locations
  * Node Name: `http://host.docker.internal:5195/api/locations`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/locations/7125970776659266116
  * Node Name: `http://host.docker.internal:5195/api/locations/7125970776659266116`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/locations/timezones
  * Node Name: `http://host.docker.internal:5195/api/locations/timezones`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/manpower
  * Node Name: `http://host.docker.internal:5195/api/manpower`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/manpower/
  * Node Name: `http://host.docker.internal:5195/api/manpower/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/manpower/2094124070110910117
  * Node Name: `http://host.docker.internal:5195/api/manpower/2094124070110910117`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/manpower/current%3Fentity_id=&day=&by=department
  * Node Name: `http://host.docker.internal:5195/api/manpower/current (by,day,entity_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/manpower/lookups
  * Node Name: `http://host.docker.internal:5195/api/manpower/lookups`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/manpower/plans
  * Node Name: `http://host.docker.internal:5195/api/manpower/plans`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/manpower/plans%3Fentity_id=&fy_start=
  * Node Name: `http://host.docker.internal:5195/api/manpower/plans (entity_id,fy_start)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/manpower/plans/10
  * Node Name: `http://host.docker.internal:5195/api/manpower/plans/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/manpower/plans/10/469918971985018855
  * Node Name: `http://host.docker.internal:5195/api/manpower/plans/10/469918971985018855`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/manpower/plans/10/export.xlsx
  * Node Name: `http://host.docker.internal:5195/api/manpower/plans/10/export.xlsx`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/manpower/plans/10/vs-actual%3Fas_of=&by=line
  * Node Name: `http://host.docker.internal:5195/api/manpower/plans/10/vs-actual (as_of,by)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/manpower/plans/3745751806941623021
  * Node Name: `http://host.docker.internal:5195/api/manpower/plans/3745751806941623021`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/manpower/settings
  * Node Name: `http://host.docker.internal:5195/api/manpower/settings`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/messaging
  * Node Name: `http://host.docker.internal:5195/api/messaging`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/messaging/
  * Node Name: `http://host.docker.internal:5195/api/messaging/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/messaging/3548989977270474650
  * Node Name: `http://host.docker.internal:5195/api/messaging/3548989977270474650`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/messaging/dlt-templates.xlsx
  * Node Name: `http://host.docker.internal:5195/api/messaging/dlt-templates.xlsx`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/messaging/log%3Fstatus=&event=&candidate_id=
  * Node Name: `http://host.docker.internal:5195/api/messaging/log (candidate_id,event,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/messaging/self-service
  * Node Name: `http://host.docker.internal:5195/api/messaging/self-service`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/messaging/self-service/3019211700624054205
  * Node Name: `http://host.docker.internal:5195/api/messaging/self-service/3019211700624054205`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/messaging/self-service/conversations%3Flimit=300
  * Node Name: `http://host.docker.internal:5195/api/messaging/self-service/conversations (limit)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/messaging/settings
  * Node Name: `http://host.docker.internal:5195/api/messaging/settings`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/messaging/sms-report
  * Node Name: `http://host.docker.internal:5195/api/messaging/sms-report`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/messaging/sms-report/
  * Node Name: `http://host.docker.internal:5195/api/messaging/sms-report/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/messaging/sms-report/6677155327277148982
  * Node Name: `http://host.docker.internal:5195/api/messaging/sms-report/6677155327277148982`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/messaging/whatsapp
  * Node Name: `http://host.docker.internal:5195/api/messaging/whatsapp`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/messaging/whatsapp/
  * Node Name: `http://host.docker.internal:5195/api/messaging/whatsapp/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/messaging/whatsapp/8341364114551467255
  * Node Name: `http://host.docker.internal:5195/api/messaging/whatsapp/8341364114551467255`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/messaging/whatsapp/file
  * Node Name: `http://host.docker.internal:5195/api/messaging/whatsapp/file`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/messaging/whatsapp/file/
  * Node Name: `http://host.docker.internal:5195/api/messaging/whatsapp/file/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/messaging/whatsapp/file/2495110030275017106
  * Node Name: `http://host.docker.internal:5195/api/messaging/whatsapp/file/2495110030275017106`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/messaging/whatsapp/file/token
  * Node Name: `http://host.docker.internal:5195/api/messaging/whatsapp/file/token`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/messaging/whatsapp/webhook
  * Node Name: `http://host.docker.internal:5195/api/messaging/whatsapp/webhook`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/notifications
  * Node Name: `http://host.docker.internal:5195/api/notifications`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/notifications/9026146377016402022
  * Node Name: `http://host.docker.internal:5195/api/notifications/9026146377016402022`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/notifications/me%3Funread_only=http%253A%252F%252Fwww.google.com%252F&limit=50
  * Node Name: `http://host.docker.internal:5195/api/notifications/me (limit,unread_only)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/notifications/me/10
  * Node Name: `http://host.docker.internal:5195/api/notifications/me/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/notifications/me/10/
  * Node Name: `http://host.docker.internal:5195/api/notifications/me/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/notifications/me/10/6404724670301496897
  * Node Name: `http://host.docker.internal:5195/api/notifications/me/10/6404724670301496897`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/notifications/me/4800967610110161516
  * Node Name: `http://host.docker.internal:5195/api/notifications/me/4800967610110161516`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/oauth
  * Node Name: `http://host.docker.internal:5195/api/oauth`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/oauth/
  * Node Name: `http://host.docker.internal:5195/api/oauth/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/oauth/4173845470213349449
  * Node Name: `http://host.docker.internal:5195/api/oauth/4173845470213349449`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/oauth/apps
  * Node Name: `http://host.docker.internal:5195/api/oauth/apps`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/oauth/apps/1305211767686401350
  * Node Name: `http://host.docker.internal:5195/api/oauth/apps/1305211767686401350`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/oauth/connected/5251295052030192370
  * Node Name: `http://host.docker.internal:5195/api/oauth/connected/5251295052030192370`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/oauth/requests
  * Node Name: `http://host.docker.internal:5195/api/oauth/requests`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/oauth/requests/
  * Node Name: `http://host.docker.internal:5195/api/oauth/requests/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/oauth/requests/1528314968801238915
  * Node Name: `http://host.docker.internal:5195/api/oauth/requests/1528314968801238915`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/oauth/requests/rid
  * Node Name: `http://host.docker.internal:5195/api/oauth/requests/rid`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/oauth/requests/rid/3628705812376234680
  * Node Name: `http://host.docker.internal:5195/api/oauth/requests/rid/3628705812376234680`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/offers
  * Node Name: `http://host.docker.internal:5195/api/offers`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/offers/
  * Node Name: `http://host.docker.internal:5195/api/offers/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/offers/10
  * Node Name: `http://host.docker.internal:5195/api/offers/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/offers/10/
  * Node Name: `http://host.docker.internal:5195/api/offers/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/offers/10/8663418084924818532
  * Node Name: `http://host.docker.internal:5195/api/offers/10/8663418084924818532`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/offers/10/pdf
  * Node Name: `http://host.docker.internal:5195/api/offers/10/pdf`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/offers/10/preview
  * Node Name: `http://host.docker.internal:5195/api/offers/10/preview`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/offers/1934757556378559682
  * Node Name: `http://host.docker.internal:5195/api/offers/1934757556378559682`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/okrs/10
  * Node Name: `http://host.docker.internal:5195/api/okrs/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/okrs/10/1384351230782004276
  * Node Name: `http://host.docker.internal:5195/api/okrs/10/1384351230782004276`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/okrs/832115402621315240
  * Node Name: `http://host.docker.internal:5195/api/okrs/832115402621315240`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/okrs/key-results
  * Node Name: `http://host.docker.internal:5195/api/okrs/key-results`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/okrs/key-results/7558036276052428434
  * Node Name: `http://host.docker.internal:5195/api/okrs/key-results/7558036276052428434`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/one-on-ones/10
  * Node Name: `http://host.docker.internal:5195/api/one-on-ones/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/one-on-ones/10/1247483487157557034
  * Node Name: `http://host.docker.internal:5195/api/one-on-ones/10/1247483487157557034`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/one-on-ones/7981499585998118509
  * Node Name: `http://host.docker.internal:5195/api/one-on-ones/7981499585998118509`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/one-on-ones/items
  * Node Name: `http://host.docker.internal:5195/api/one-on-ones/items`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/one-on-ones/items/364304033103449755
  * Node Name: `http://host.docker.internal:5195/api/one-on-ones/items/364304033103449755`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/org
  * Node Name: `http://host.docker.internal:5195/api/org`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/org/
  * Node Name: `http://host.docker.internal:5195/api/org/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/org/6083392175259526195
  * Node Name: `http://host.docker.internal:5195/api/org/6083392175259526195`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/org/divisions
  * Node Name: `http://host.docker.internal:5195/api/org/divisions`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/org/divisions/
  * Node Name: `http://host.docker.internal:5195/api/org/divisions/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/org/divisions/6097499213668655443
  * Node Name: `http://host.docker.internal:5195/api/org/divisions/6097499213668655443`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/org/documents
  * Node Name: `http://host.docker.internal:5195/api/org/documents`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/org/documents/
  * Node Name: `http://host.docker.internal:5195/api/org/documents/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/org/documents/7026885957147001757
  * Node Name: `http://host.docker.internal:5195/api/org/documents/7026885957147001757`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/org/employees
  * Node Name: `http://host.docker.internal:5195/api/org/employees`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/org/employees/
  * Node Name: `http://host.docker.internal:5195/api/org/employees/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/org/employees/10
  * Node Name: `http://host.docker.internal:5195/api/org/employees/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/org/employees/10/
  * Node Name: `http://host.docker.internal:5195/api/org/employees/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/org/employees/10/7133480910751426148
  * Node Name: `http://host.docker.internal:5195/api/org/employees/10/7133480910751426148`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/org/employees/10/documents
  * Node Name: `http://host.docker.internal:5195/api/org/employees/10/documents`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/org/employees/5449680349355733059
  * Node Name: `http://host.docker.internal:5195/api/org/employees/5449680349355733059`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/org/entities
  * Node Name: `http://host.docker.internal:5195/api/org/entities`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/org/entities/10
  * Node Name: `http://host.docker.internal:5195/api/org/entities/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/org/entities/10/1348480466920280367
  * Node Name: `http://host.docker.internal:5195/api/org/entities/10/1348480466920280367`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/org/entities/7904735948745522534
  * Node Name: `http://host.docker.internal:5195/api/org/entities/7904735948745522534`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/org/expiring%3Fdays=90
  * Node Name: `http://host.docker.internal:5195/api/org/expiring (days)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/org/hr-access
  * Node Name: `http://host.docker.internal:5195/api/org/hr-access`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/org/hr-access/728256334729451983
  * Node Name: `http://host.docker.internal:5195/api/org/hr-access/728256334729451983`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/org/nationals
  * Node Name: `http://host.docker.internal:5195/api/org/nationals`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/overtime%3Fscope=mine&status=all&start=&end=
  * Node Name: `http://host.docker.internal:5195/api/overtime (end,scope,start,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/overtime/10
  * Node Name: `http://host.docker.internal:5195/api/overtime/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/overtime/10/
  * Node Name: `http://host.docker.internal:5195/api/overtime/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/overtime/10/1923356710902471192
  * Node Name: `http://host.docker.internal:5195/api/overtime/10/1923356710902471192`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/overtime/3149949562771669158
  * Node Name: `http://host.docker.internal:5195/api/overtime/3149949562771669158`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/pay-grades
  * Node Name: `http://host.docker.internal:5195/api/pay-grades`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/pay-grades%3Finclude_inactive=false
  * Node Name: `http://host.docker.internal:5195/api/pay-grades (include_inactive)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/pay-grades%3Finclude_inactive=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/pay-grades (include_inactive)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/pay-grades/1769049406800012589
  * Node Name: `http://host.docker.internal:5195/api/pay-grades/1769049406800012589`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/pay-revisions
  * Node Name: `http://host.docker.internal:5195/api/pay-revisions`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/pay-revisions/10
  * Node Name: `http://host.docker.internal:5195/api/pay-revisions/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/pay-revisions/10/6991239435947412669
  * Node Name: `http://host.docker.internal:5195/api/pay-revisions/10/6991239435947412669`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/pay-revisions/10/export
  * Node Name: `http://host.docker.internal:5195/api/pay-revisions/10/export`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/pay-revisions/10/lines
  * Node Name: `http://host.docker.internal:5195/api/pay-revisions/10/lines`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/pay-revisions/10/lines/1738168550378795590
  * Node Name: `http://host.docker.internal:5195/api/pay-revisions/10/lines/1738168550378795590`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/pay-revisions/7810145476194096653
  * Node Name: `http://host.docker.internal:5195/api/pay-revisions/7810145476194096653`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/pay-revisions/review-cycles
  * Node Name: `http://host.docker.internal:5195/api/pay-revisions/review-cycles`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees
  * Node Name: `http://host.docker.internal:5195/api/payees`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees%3Factive=
  * Node Name: `http://host.docker.internal:5195/api/payees (active)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/10
  * Node Name: `http://host.docker.internal:5195/api/payees/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/10/999043747089378226
  * Node Name: `http://host.docker.internal:5195/api/payees/10/999043747089378226`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/5903715888462777984
  * Node Name: `http://host.docker.internal:5195/api/payees/5903715888462777984`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/bills
  * Node Name: `http://host.docker.internal:5195/api/payees/bills`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/bills%3Fstatus=&payee_id=
  * Node Name: `http://host.docker.internal:5195/api/payees/bills (payee_id,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/bills/10
  * Node Name: `http://host.docker.internal:5195/api/payees/bills/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/bills/10/3016984787885670359
  * Node Name: `http://host.docker.internal:5195/api/payees/bills/10/3016984787885670359`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/bills/10/file
  * Node Name: `http://host.docker.internal:5195/api/payees/bills/10/file`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/bills/1148828130564008914
  * Node Name: `http://host.docker.internal:5195/api/payees/bills/1148828130564008914`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/certificates
  * Node Name: `http://host.docker.internal:5195/api/payees/certificates`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/certificates/970414406125641002
  * Node Name: `http://host.docker.internal:5195/api/payees/certificates/970414406125641002`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/from-agency
  * Node Name: `http://host.docker.internal:5195/api/payees/from-agency`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/from-agency/1786122355831316343
  * Node Name: `http://host.docker.internal:5195/api/payees/from-agency/1786122355831316343`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/ledger%3Ftax_year=
  * Node Name: `http://host.docker.internal:5195/api/payees/ledger (tax_year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/tds-certificates
  * Node Name: `http://host.docker.internal:5195/api/payees/tds-certificates`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/tds-certificates%3Ftax_year=10&quarter=10
  * Node Name: `http://host.docker.internal:5195/api/payees/tds-certificates (quarter,tax_year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/tds-certificates/10
  * Node Name: `http://host.docker.internal:5195/api/payees/tds-certificates/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/tds-certificates/10/
  * Node Name: `http://host.docker.internal:5195/api/payees/tds-certificates/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/tds-certificates/10/8634717561070054475
  * Node Name: `http://host.docker.internal:5195/api/payees/tds-certificates/10/8634717561070054475`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/tds-certificates/10/file
  * Node Name: `http://host.docker.internal:5195/api/payees/tds-certificates/10/file`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/tds-certificates/1525124109209282725
  * Node Name: `http://host.docker.internal:5195/api/payees/tds-certificates/1525124109209282725`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/tds-preview%3Fpayee_id=10&amount=3&bill_date=bill_date&category=&bill_id=
  * Node Name: `http://host.docker.internal:5195/api/payees/tds-preview (amount,bill_date,bill_id,category,payee_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/tds-rates
  * Node Name: `http://host.docker.internal:5195/api/payees/tds-rates`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/tds-rates%3Ftax_year=
  * Node Name: `http://host.docker.internal:5195/api/payees/tds-rates (tax_year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/tds-rates/5858110989842781749
  * Node Name: `http://host.docker.internal:5195/api/payees/tds-rates/5858110989842781749`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts
  * Node Name: `http://host.docker.internal:5195/api/payouts`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/
  * Node Name: `http://host.docker.internal:5195/api/payouts/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/5845917801388783185
  * Node Name: `http://host.docker.internal:5195/api/payouts/5845917801388783185`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/accounts
  * Node Name: `http://host.docker.internal:5195/api/payouts/accounts`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/accounts%3Fentity_id=
  * Node Name: `http://host.docker.internal:5195/api/payouts/accounts (entity_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/accounts/642798501512131326
  * Node Name: `http://host.docker.internal:5195/api/payouts/accounts/642798501512131326`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/batches
  * Node Name: `http://host.docker.internal:5195/api/payouts/batches`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/batches%3Fstatus=
  * Node Name: `http://host.docker.internal:5195/api/payouts/batches (status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/batches/10
  * Node Name: `http://host.docker.internal:5195/api/payouts/batches/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/batches/10/5238698946360357600
  * Node Name: `http://host.docker.internal:5195/api/payouts/batches/10/5238698946360357600`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/batches/10/file
  * Node Name: `http://host.docker.internal:5195/api/payouts/batches/10/file`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/batches/3779809065988804417
  * Node Name: `http://host.docker.internal:5195/api/payouts/batches/3779809065988804417`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/layouts
  * Node Name: `http://host.docker.internal:5195/api/payouts/layouts`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/layouts/7659206831052970456
  * Node Name: `http://host.docker.internal:5195/api/payouts/layouts/7659206831052970456`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/lines
  * Node Name: `http://host.docker.internal:5195/api/payouts/lines`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/lines/
  * Node Name: `http://host.docker.internal:5195/api/payouts/lines/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/lines/10
  * Node Name: `http://host.docker.internal:5195/api/payouts/lines/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/lines/10/
  * Node Name: `http://host.docker.internal:5195/api/payouts/lines/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/lines/10/7911323156751633251
  * Node Name: `http://host.docker.internal:5195/api/payouts/lines/10/7911323156751633251`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/lines/1830100410559140285
  * Node Name: `http://host.docker.internal:5195/api/payouts/lines/1830100410559140285`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/razorpayx
  * Node Name: `http://host.docker.internal:5195/api/payouts/razorpayx`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/razorpayx/
  * Node Name: `http://host.docker.internal:5195/api/payouts/razorpayx/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/razorpayx/7505858968304158592
  * Node Name: `http://host.docker.internal:5195/api/payouts/razorpayx/7505858968304158592`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/reconciliation%3Fyear=10&month=10&entity_id=
  * Node Name: `http://host.docker.internal:5195/api/payouts/reconciliation (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll
  * Node Name: `http://host.docker.internal:5195/api/payroll`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/
  * Node Name: `http://host.docker.internal:5195/api/payroll/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/10
  * Node Name: `http://host.docker.internal:5195/api/payroll/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/6891524260721244241
  * Node Name: `http://host.docker.internal:5195/api/payroll/6891524260721244241`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/compute
  * Node Name: `http://host.docker.internal:5195/api/payroll/compute`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/compute/10
  * Node Name: `http://host.docker.internal:5195/api/payroll/compute/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/compute/10/
  * Node Name: `http://host.docker.internal:5195/api/payroll/compute/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/compute/10/10
  * Node Name: `http://host.docker.internal:5195/api/payroll/compute/10/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/compute/10/10/
  * Node Name: `http://host.docker.internal:5195/api/payroll/compute/10/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/compute/10/10/8591352014348064864
  * Node Name: `http://host.docker.internal:5195/api/payroll/compute/10/10/8591352014348064864`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/compute/10/5387650143625790672
  * Node Name: `http://host.docker.internal:5195/api/payroll/compute/10/5387650143625790672`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/compute/7338630194681165951
  * Node Name: `http://host.docker.internal:5195/api/payroll/compute/7338630194681165951`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/holds
  * Node Name: `http://host.docker.internal:5195/api/payroll/holds`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/holds%3Factive=true
  * Node Name: `http://host.docker.internal:5195/api/payroll/holds (active)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/holds/10
  * Node Name: `http://host.docker.internal:5195/api/payroll/holds/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/holds/10/3016489416844647134
  * Node Name: `http://host.docker.internal:5195/api/payroll/holds/10/3016489416844647134`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/holds/331878795373804425
  * Node Name: `http://host.docker.internal:5195/api/payroll/holds/331878795373804425`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/holds/released.csv%3Fstart=start&end=end
  * Node Name: `http://host.docker.internal:5195/api/payroll/holds/released.csv (end,start)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/inputs
  * Node Name: `http://host.docker.internal:5195/api/payroll/inputs`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/inputs%3Fyear=10&month=10&entity_id=&location_id=
  * Node Name: `http://host.docker.internal:5195/api/payroll/inputs (entity_id,location_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/inputs/2950164966604731430
  * Node Name: `http://host.docker.internal:5195/api/payroll/inputs/2950164966604731430`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/inputs/employee
  * Node Name: `http://host.docker.internal:5195/api/payroll/inputs/employee`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/inputs/employee/
  * Node Name: `http://host.docker.internal:5195/api/payroll/inputs/employee/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/inputs/employee/10
  * Node Name: `http://host.docker.internal:5195/api/payroll/inputs/employee/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/inputs/employee/10%3Fyear=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/payroll/inputs/employee/10 (month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/inputs/employee/10/5561149938097528057
  * Node Name: `http://host.docker.internal:5195/api/payroll/inputs/employee/10/5561149938097528057`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/inputs/employee/625807419283749426
  * Node Name: `http://host.docker.internal:5195/api/payroll/inputs/employee/625807419283749426`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/inputs/item
  * Node Name: `http://host.docker.internal:5195/api/payroll/inputs/item`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/inputs/item/
  * Node Name: `http://host.docker.internal:5195/api/payroll/inputs/item/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/inputs/item/5057050040283269684
  * Node Name: `http://host.docker.internal:5195/api/payroll/inputs/item/5057050040283269684`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/inputs/register.xlsx%3Fyear=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/payroll/inputs/register.xlsx (month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/inputs/sheet.xlsx%3Fyear=10&month=10&entity_id=&location_id=
  * Node Name: `http://host.docker.internal:5195/api/payroll/inputs/sheet.xlsx (entity_id,location_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/off-cycle
  * Node Name: `http://host.docker.internal:5195/api/payroll/off-cycle`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/off-cycle%3Fyear=
  * Node Name: `http://host.docker.internal:5195/api/payroll/off-cycle (year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/off-cycle/10
  * Node Name: `http://host.docker.internal:5195/api/payroll/off-cycle/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/off-cycle/10.xlsx
  * Node Name: `http://host.docker.internal:5195/api/payroll/off-cycle/10.xlsx`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/off-cycle/10/8622518728995679240
  * Node Name: `http://host.docker.internal:5195/api/payroll/off-cycle/10/8622518728995679240`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/off-cycle/10/bank.csv
  * Node Name: `http://host.docker.internal:5195/api/payroll/off-cycle/10/bank.csv`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/off-cycle/10/people
  * Node Name: `http://host.docker.internal:5195/api/payroll/off-cycle/10/people`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/off-cycle/10/people/2392295768341174463
  * Node Name: `http://host.docker.internal:5195/api/payroll/off-cycle/10/people/2392295768341174463`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/off-cycle/8149272619088970002
  * Node Name: `http://host.docker.internal:5195/api/payroll/off-cycle/8149272619088970002`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/record
  * Node Name: `http://host.docker.internal:5195/api/payroll/record`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/record/10
  * Node Name: `http://host.docker.internal:5195/api/payroll/record/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/record/10/4618532955799915962
  * Node Name: `http://host.docker.internal:5195/api/payroll/record/10/4618532955799915962`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/record/10/payslip.pdf%3Flang=en
  * Node Name: `http://host.docker.internal:5195/api/payroll/record/10/payslip.pdf (lang)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/record/10/payslip.pdf%3Flang=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/payroll/record/10/payslip.pdf (lang)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/record/7699299389613623433
  * Node Name: `http://host.docker.internal:5195/api/payroll/record/7699299389613623433`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/records
  * Node Name: `http://host.docker.internal:5195/api/payroll/records`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/records/10
  * Node Name: `http://host.docker.internal:5195/api/payroll/records/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/records/10/
  * Node Name: `http://host.docker.internal:5195/api/payroll/records/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/records/10/5209935662298832747
  * Node Name: `http://host.docker.internal:5195/api/payroll/records/10/5209935662298832747`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/records/3947188367896947876
  * Node Name: `http://host.docker.internal:5195/api/payroll/records/3947188367896947876`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/runs
  * Node Name: `http://host.docker.internal:5195/api/payroll/runs`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/runs/10
  * Node Name: `http://host.docker.internal:5195/api/payroll/runs/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/runs/10.xlsx
  * Node Name: `http://host.docker.internal:5195/api/payroll/runs/10.xlsx`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/runs/10/5878795490107619842
  * Node Name: `http://host.docker.internal:5195/api/payroll/runs/10/5878795490107619842`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/runs/10/progress
  * Node Name: `http://host.docker.internal:5195/api/payroll/runs/10/progress`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/runs/4616560526621773759
  * Node Name: `http://host.docker.internal:5195/api/payroll/runs/4616560526621773759`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance
  * Node Name: `http://host.docker.internal:5195/api/performance`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/
  * Node Name: `http://host.docker.internal:5195/api/performance/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/1883567888838031032
  * Node Name: `http://host.docker.internal:5195/api/performance/1883567888838031032`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/cycles
  * Node Name: `http://host.docker.internal:5195/api/performance/cycles`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/cycles/10
  * Node Name: `http://host.docker.internal:5195/api/performance/cycles/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/cycles/10/7122809597337964367
  * Node Name: `http://host.docker.internal:5195/api/performance/cycles/10/7122809597337964367`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/cycles/10/calibration
  * Node Name: `http://host.docker.internal:5195/api/performance/cycles/10/calibration`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/cycles/10/export
  * Node Name: `http://host.docker.internal:5195/api/performance/cycles/10/export`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/cycles/10/preview
  * Node Name: `http://host.docker.internal:5195/api/performance/cycles/10/preview`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/cycles/8876648675607441742
  * Node Name: `http://host.docker.internal:5195/api/performance/cycles/8876648675607441742`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/employees
  * Node Name: `http://host.docker.internal:5195/api/performance/employees`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/employees/
  * Node Name: `http://host.docker.internal:5195/api/performance/employees/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/employees/10
  * Node Name: `http://host.docker.internal:5195/api/performance/employees/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/employees/10/
  * Node Name: `http://host.docker.internal:5195/api/performance/employees/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/employees/10/4405131420783600207
  * Node Name: `http://host.docker.internal:5195/api/performance/employees/10/4405131420783600207`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/employees/10/ratings
  * Node Name: `http://host.docker.internal:5195/api/performance/employees/10/ratings`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/employees/383235076436825855
  * Node Name: `http://host.docker.internal:5195/api/performance/employees/383235076436825855`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/forms
  * Node Name: `http://host.docker.internal:5195/api/performance/forms`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/forms/
  * Node Name: `http://host.docker.internal:5195/api/performance/forms/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/forms/10
  * Node Name: `http://host.docker.internal:5195/api/performance/forms/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/forms/10/7802429040536255748
  * Node Name: `http://host.docker.internal:5195/api/performance/forms/10/7802429040536255748`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/forms/9017883038423906633
  * Node Name: `http://host.docker.internal:5195/api/performance/forms/9017883038423906633`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/peers
  * Node Name: `http://host.docker.internal:5195/api/performance/peers`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/peers/
  * Node Name: `http://host.docker.internal:5195/api/performance/peers/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/peers/10
  * Node Name: `http://host.docker.internal:5195/api/performance/peers/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/peers/10/2240060428878132947
  * Node Name: `http://host.docker.internal:5195/api/performance/peers/10/2240060428878132947`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/peers/6895665130874765367
  * Node Name: `http://host.docker.internal:5195/api/performance/peers/6895665130874765367`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/pips/10
  * Node Name: `http://host.docker.internal:5195/api/performance/pips/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/pips/10/5799914145400471577
  * Node Name: `http://host.docker.internal:5195/api/performance/pips/10/5799914145400471577`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/pips/10/outcome
  * Node Name: `http://host.docker.internal:5195/api/performance/pips/10/outcome`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/pips/10/outcome/3591762255929289189
  * Node Name: `http://host.docker.internal:5195/api/performance/pips/10/outcome/3591762255929289189`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/pips/3631010804706866697
  * Node Name: `http://host.docker.internal:5195/api/performance/pips/3631010804706866697`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/templates
  * Node Name: `http://host.docker.internal:5195/api/performance/templates`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/templates/4391110221193102436
  * Node Name: `http://host.docker.internal:5195/api/performance/templates/4391110221193102436`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/preboarding
  * Node Name: `http://host.docker.internal:5195/api/preboarding`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/preboarding/
  * Node Name: `http://host.docker.internal:5195/api/preboarding/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/preboarding/798260664084663708
  * Node Name: `http://host.docker.internal:5195/api/preboarding/798260664084663708`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/preboarding/settings
  * Node Name: `http://host.docker.internal:5195/api/preboarding/settings`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy
  * Node Name: `http://host.docker.internal:5195/api/privacy`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/
  * Node Name: `http://host.docker.internal:5195/api/privacy/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/6327726370164335328
  * Node Name: `http://host.docker.internal:5195/api/privacy/6327726370164335328`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/breaches
  * Node Name: `http://host.docker.internal:5195/api/privacy/breaches`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/breaches/10
  * Node Name: `http://host.docker.internal:5195/api/privacy/breaches/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/breaches/7638332489112971668
  * Node Name: `http://host.docker.internal:5195/api/privacy/breaches/7638332489112971668`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/holds
  * Node Name: `http://host.docker.internal:5195/api/privacy/holds`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/holds/10
  * Node Name: `http://host.docker.internal:5195/api/privacy/holds/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/holds/10/
  * Node Name: `http://host.docker.internal:5195/api/privacy/holds/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/holds/10/1282426311604642006
  * Node Name: `http://host.docker.internal:5195/api/privacy/holds/10/1282426311604642006`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/holds/2798530591486137769
  * Node Name: `http://host.docker.internal:5195/api/privacy/holds/2798530591486137769`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/me%3Flang=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/privacy/me (lang)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/me/7615697135895131905
  * Node Name: `http://host.docker.internal:5195/api/privacy/me/7615697135895131905`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/notices
  * Node Name: `http://host.docker.internal:5195/api/privacy/notices`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/notices/10
  * Node Name: `http://host.docker.internal:5195/api/privacy/notices/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/notices/10/2518012513912814100
  * Node Name: `http://host.docker.internal:5195/api/privacy/notices/10/2518012513912814100`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/notices/6825007896493801330
  * Node Name: `http://host.docker.internal:5195/api/privacy/notices/6825007896493801330`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/notices/template
  * Node Name: `http://host.docker.internal:5195/api/privacy/notices/template`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/report
  * Node Name: `http://host.docker.internal:5195/api/privacy/report`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/retention
  * Node Name: `http://host.docker.internal:5195/api/privacy/retention`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/retention/1584139921401089067
  * Node Name: `http://host.docker.internal:5195/api/privacy/retention/1584139921401089067`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/retention/preview%3Fdays=30
  * Node Name: `http://host.docker.internal:5195/api/privacy/retention/preview (days)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/probation
  * Node Name: `http://host.docker.internal:5195/api/probation`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/probation%3Fview=all&days=30
  * Node Name: `http://host.docker.internal:5195/api/probation (days,view)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/probation%3Fview=http%253A%252F%252Fwww.google.com%252F&days=30
  * Node Name: `http://host.docker.internal:5195/api/probation (days,view)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/probation/7921822910161430390
  * Node Name: `http://host.docker.internal:5195/api/probation/7921822910161430390`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/probation/decisions
  * Node Name: `http://host.docker.internal:5195/api/probation/decisions`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/probation/decisions/
  * Node Name: `http://host.docker.internal:5195/api/probation/decisions/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/probation/decisions/10
  * Node Name: `http://host.docker.internal:5195/api/probation/decisions/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/probation/decisions/10/
  * Node Name: `http://host.docker.internal:5195/api/probation/decisions/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/probation/decisions/10/2948619092538513464
  * Node Name: `http://host.docker.internal:5195/api/probation/decisions/10/2948619092538513464`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/probation/decisions/3435900432249004643
  * Node Name: `http://host.docker.internal:5195/api/probation/decisions/3435900432249004643`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/probation/employees
  * Node Name: `http://host.docker.internal:5195/api/probation/employees`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/probation/employees/
  * Node Name: `http://host.docker.internal:5195/api/probation/employees/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/probation/employees/10
  * Node Name: `http://host.docker.internal:5195/api/probation/employees/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/probation/employees/10/8001634330902487910
  * Node Name: `http://host.docker.internal:5195/api/probation/employees/10/8001634330902487910`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/probation/employees/6615013399414406595
  * Node Name: `http://host.docker.internal:5195/api/probation/employees/6615013399414406595`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/probation/policies
  * Node Name: `http://host.docker.internal:5195/api/probation/policies`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/probation/policies/5061626372838816102
  * Node Name: `http://host.docker.internal:5195/api/probation/policies/5061626372838816102`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/probation/reviews
  * Node Name: `http://host.docker.internal:5195/api/probation/reviews`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/probation/reviews/
  * Node Name: `http://host.docker.internal:5195/api/probation/reviews/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/probation/reviews/10
  * Node Name: `http://host.docker.internal:5195/api/probation/reviews/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/probation/reviews/10/4590552883620765188
  * Node Name: `http://host.docker.internal:5195/api/probation/reviews/10/4590552883620765188`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/probation/reviews/9002148140994228535
  * Node Name: `http://host.docker.internal:5195/api/probation/reviews/9002148140994228535`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/profile
  * Node Name: `http://host.docker.internal:5195/api/profile`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/profile/
  * Node Name: `http://host.docker.internal:5195/api/profile/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/profile/1393312541469053659
  * Node Name: `http://host.docker.internal:5195/api/profile/1393312541469053659`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/profile/me/5801086157138871506
  * Node Name: `http://host.docker.internal:5195/api/profile/me/5801086157138871506`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/profile/requests
  * Node Name: `http://host.docker.internal:5195/api/profile/requests`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/profile/requests%3Fstatus=pending
  * Node Name: `http://host.docker.internal:5195/api/profile/requests (status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/profile/requests/10
  * Node Name: `http://host.docker.internal:5195/api/profile/requests/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/profile/requests/10/2302635605227540695
  * Node Name: `http://host.docker.internal:5195/api/profile/requests/10/2302635605227540695`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/profile/requests/10/proof
  * Node Name: `http://host.docker.internal:5195/api/profile/requests/10/proof`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/profile/requests/5384262992399281835
  * Node Name: `http://host.docker.internal:5195/api/profile/requests/5384262992399281835`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public
  * Node Name: `http://host.docker.internal:5195/api/public`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/
  * Node Name: `http://host.docker.internal:5195/api/public/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/2303764991572660489
  * Node Name: `http://host.docker.internal:5195/api/public/2303764991572660489`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/app
  * Node Name: `http://host.docker.internal:5195/api/public/app`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/app/
  * Node Name: `http://host.docker.internal:5195/api/public/app/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/app/4748391508777005802
  * Node Name: `http://host.docker.internal:5195/api/public/app/4748391508777005802`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/app/qr.png%3Forigin=origin
  * Node Name: `http://host.docker.internal:5195/api/public/app/qr.png (origin)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/apps
  * Node Name: `http://host.docker.internal:5195/api/public/apps`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/apps/
  * Node Name: `http://host.docker.internal:5195/api/public/apps/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/apps/517180326142422773
  * Node Name: `http://host.docker.internal:5195/api/public/apps/517180326142422773`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/calendar
  * Node Name: `http://host.docker.internal:5195/api/public/calendar`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/calendar/
  * Node Name: `http://host.docker.internal:5195/api/public/calendar/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/calendar/8073621931732803031
  * Node Name: `http://host.docker.internal:5195/api/public/calendar/8073621931732803031`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/calendar/token.ics
  * Node Name: `http://host.docker.internal:5195/api/public/calendar/token.ics`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/careers
  * Node Name: `http://host.docker.internal:5195/api/public/careers`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/careers/
  * Node Name: `http://host.docker.internal:5195/api/public/careers/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/careers/10
  * Node Name: `http://host.docker.internal:5195/api/public/careers/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/careers/10/3964366299755477180
  * Node Name: `http://host.docker.internal:5195/api/public/careers/10/3964366299755477180`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/careers/10/jobs
  * Node Name: `http://host.docker.internal:5195/api/public/careers/10/jobs`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/careers/10/jobs%3Fq=&location_id=&lang=en
  * Node Name: `http://host.docker.internal:5195/api/public/careers/10/jobs (lang,location_id,q)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/careers/10/jobs/7773337019777796241
  * Node Name: `http://host.docker.internal:5195/api/public/careers/10/jobs/7773337019777796241`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/careers/10/jobs/code%3Flang=en
  * Node Name: `http://host.docker.internal:5195/api/public/careers/10/jobs/code (lang)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/careers/10/jobs/code%3Flang=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/public/careers/10/jobs/code (lang)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/careers/10/logo
  * Node Name: `http://host.docker.internal:5195/api/public/careers/10/logo`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/careers/10/otp
  * Node Name: `http://host.docker.internal:5195/api/public/careers/10/otp`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/careers/10/otp/1861622963439893909
  * Node Name: `http://host.docker.internal:5195/api/public/careers/10/otp/1861622963439893909`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/careers/10/sitemap.xml
  * Node Name: `http://host.docker.internal:5195/api/public/careers/10/sitemap.xml`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/careers/4812412463632271761
  * Node Name: `http://host.docker.internal:5195/api/public/careers/4812412463632271761`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/careers/chat
  * Node Name: `http://host.docker.internal:5195/api/public/careers/chat`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/careers/chat/
  * Node Name: `http://host.docker.internal:5195/api/public/careers/chat/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/careers/chat/58530987761960600
  * Node Name: `http://host.docker.internal:5195/api/public/careers/chat/58530987761960600`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/careers/chat/history%3Ftoken=token&after=
  * Node Name: `http://host.docker.internal:5195/api/public/careers/chat/history (after,token)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/careers/link
  * Node Name: `http://host.docker.internal:5195/api/public/careers/link`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/careers/link/
  * Node Name: `http://host.docker.internal:5195/api/public/careers/link/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/careers/link/5655025201251766139
  * Node Name: `http://host.docker.internal:5195/api/public/careers/link/5655025201251766139`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/careers/link/token
  * Node Name: `http://host.docker.internal:5195/api/public/careers/link/token`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/careers/link/token%3Flang=en
  * Node Name: `http://host.docker.internal:5195/api/public/careers/link/token (lang)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/careers/link/token%3Flang=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/public/careers/link/token (lang)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/careers/link/token/730603567610957419
  * Node Name: `http://host.docker.internal:5195/api/public/careers/link/token/730603567610957419`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/hiring
  * Node Name: `http://host.docker.internal:5195/api/public/hiring`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/hiring/
  * Node Name: `http://host.docker.internal:5195/api/public/hiring/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/hiring/10
  * Node Name: `http://host.docker.internal:5195/api/public/hiring/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/hiring/10/
  * Node Name: `http://host.docker.internal:5195/api/public/hiring/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/hiring/10/30911146165678680
  * Node Name: `http://host.docker.internal:5195/api/public/hiring/10/30911146165678680`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/hiring/8313297570221026541
  * Node Name: `http://host.docker.internal:5195/api/public/hiring/8313297570221026541`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/hiring/agency
  * Node Name: `http://host.docker.internal:5195/api/public/hiring/agency`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/hiring/agency/
  * Node Name: `http://host.docker.internal:5195/api/public/hiring/agency/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/hiring/agency/218122663151115240
  * Node Name: `http://host.docker.internal:5195/api/public/hiring/agency/218122663151115240`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/hiring/agency/token
  * Node Name: `http://host.docker.internal:5195/api/public/hiring/agency/token`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/hiring/mail
  * Node Name: `http://host.docker.internal:5195/api/public/hiring/mail`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/hiring/mail/
  * Node Name: `http://host.docker.internal:5195/api/public/hiring/mail/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/hiring/mail/7668012918025295671
  * Node Name: `http://host.docker.internal:5195/api/public/hiring/mail/7668012918025295671`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/interview
  * Node Name: `http://host.docker.internal:5195/api/public/interview`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/interview/
  * Node Name: `http://host.docker.internal:5195/api/public/interview/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/interview/6519024581385567463
  * Node Name: `http://host.docker.internal:5195/api/public/interview/6519024581385567463`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/interview/book
  * Node Name: `http://host.docker.internal:5195/api/public/interview/book`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/interview/book/
  * Node Name: `http://host.docker.internal:5195/api/public/interview/book/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/interview/book/8469742751669570622
  * Node Name: `http://host.docker.internal:5195/api/public/interview/book/8469742751669570622`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/interview/book/token
  * Node Name: `http://host.docker.internal:5195/api/public/interview/book/token`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/interview/book/token%3Flang=en
  * Node Name: `http://host.docker.internal:5195/api/public/interview/book/token (lang)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/interview/book/token/7409201011788995361
  * Node Name: `http://host.docker.internal:5195/api/public/interview/book/token/7409201011788995361`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/interview/token
  * Node Name: `http://host.docker.internal:5195/api/public/interview/token`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/interview/token/
  * Node Name: `http://host.docker.internal:5195/api/public/interview/token/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/interview/token/5428362644405544262
  * Node Name: `http://host.docker.internal:5195/api/public/interview/token/5428362644405544262`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/interview/token/code
  * Node Name: `http://host.docker.internal:5195/api/public/interview/token/code`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/interview/token/code%3Flang=en
  * Node Name: `http://host.docker.internal:5195/api/public/interview/token/code (lang)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/interview/token/code/6462416587492000901
  * Node Name: `http://host.docker.internal:5195/api/public/interview/token/code/6462416587492000901`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/interview/token/code/qr.png
  * Node Name: `http://host.docker.internal:5195/api/public/interview/token/code/qr.png`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/join
  * Node Name: `http://host.docker.internal:5195/api/public/join`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/join/
  * Node Name: `http://host.docker.internal:5195/api/public/join/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/join/6253901249289340765
  * Node Name: `http://host.docker.internal:5195/api/public/join/6253901249289340765`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/join/token
  * Node Name: `http://host.docker.internal:5195/api/public/join/token`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/join/token/3719851275183708809
  * Node Name: `http://host.docker.internal:5195/api/public/join/token/3719851275183708809`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/join/token/appointment
  * Node Name: `http://host.docker.internal:5195/api/public/join/token/appointment`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/join/token/appointment/7142601876522533458
  * Node Name: `http://host.docker.internal:5195/api/public/join/token/appointment/7142601876522533458`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/join/token/appointment/pages
  * Node Name: `http://host.docker.internal:5195/api/public/join/token/appointment/pages`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/join/token/appointment/pages/
  * Node Name: `http://host.docker.internal:5195/api/public/join/token/appointment/pages/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/join/token/appointment/pages/10
  * Node Name: `http://host.docker.internal:5195/api/public/join/token/appointment/pages/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/join/token/appointment/pages/8841774185942082631
  * Node Name: `http://host.docker.internal:5195/api/public/join/token/appointment/pages/8841774185942082631`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/join/token/files
  * Node Name: `http://host.docker.internal:5195/api/public/join/token/files`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/join/token/files/7286751559462542058
  * Node Name: `http://host.docker.internal:5195/api/public/join/token/files/7286751559462542058`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/join/token/form
  * Node Name: `http://host.docker.internal:5195/api/public/join/token/form`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/join/token/sections
  * Node Name: `http://host.docker.internal:5195/api/public/join/token/sections`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/join/token/sections/
  * Node Name: `http://host.docker.internal:5195/api/public/join/token/sections/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/join/token/sections/7571738091361978251
  * Node Name: `http://host.docker.internal:5195/api/public/join/token/sections/7571738091361978251`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/learning
  * Node Name: `http://host.docker.internal:5195/api/public/learning`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/learning/
  * Node Name: `http://host.docker.internal:5195/api/public/learning/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/learning/3486043922495283191
  * Node Name: `http://host.docker.internal:5195/api/public/learning/3486043922495283191`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/learning/certificates
  * Node Name: `http://host.docker.internal:5195/api/public/learning/certificates`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/learning/certificates/
  * Node Name: `http://host.docker.internal:5195/api/public/learning/certificates/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/learning/certificates/number%3Fk=https%253A%252F%252F2330932183231712238%25252eowasp%25252eorg
  * Node Name: `http://host.docker.internal:5195/api/public/learning/certificates/number (k)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/offer
  * Node Name: `http://host.docker.internal:5195/api/public/offer`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/offer/
  * Node Name: `http://host.docker.internal:5195/api/public/offer/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/offer/4594160355630146150
  * Node Name: `http://host.docker.internal:5195/api/public/offer/4594160355630146150`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/offer/token
  * Node Name: `http://host.docker.internal:5195/api/public/offer/token`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/offer/token/3514685172064862011
  * Node Name: `http://host.docker.internal:5195/api/public/offer/token/3514685172064862011`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/offer/token/letter
  * Node Name: `http://host.docker.internal:5195/api/public/offer/token/letter`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/offer/token/letter/8928311277370724
  * Node Name: `http://host.docker.internal:5195/api/public/offer/token/letter/8928311277370724`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/offer/token/letter/pages
  * Node Name: `http://host.docker.internal:5195/api/public/offer/token/letter/pages`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/offer/token/letter/pages/
  * Node Name: `http://host.docker.internal:5195/api/public/offer/token/letter/pages/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/offer/token/letter/pages/10
  * Node Name: `http://host.docker.internal:5195/api/public/offer/token/letter/pages/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/offer/token/letter/pages/2932034004606005283
  * Node Name: `http://host.docker.internal:5195/api/public/offer/token/letter/pages/2932034004606005283`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/payee-certificates
  * Node Name: `http://host.docker.internal:5195/api/public/payee-certificates`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/payee-certificates/
  * Node Name: `http://host.docker.internal:5195/api/public/payee-certificates/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/payee-certificates/1192150494030224846
  * Node Name: `http://host.docker.internal:5195/api/public/payee-certificates/1192150494030224846`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/payee-certificates/token
  * Node Name: `http://host.docker.internal:5195/api/public/payee-certificates/token`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/sign
  * Node Name: `http://host.docker.internal:5195/api/public/sign`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/sign/
  * Node Name: `http://host.docker.internal:5195/api/public/sign/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/sign/2496378700905451863
  * Node Name: `http://host.docker.internal:5195/api/public/sign/2496378700905451863`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/sign/token
  * Node Name: `http://host.docker.internal:5195/api/public/sign/token`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/sign/token/2862134391778849049
  * Node Name: `http://host.docker.internal:5195/api/public/sign/token/2862134391778849049`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/sign/token/document
  * Node Name: `http://host.docker.internal:5195/api/public/sign/token/document`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/sign/token/final
  * Node Name: `http://host.docker.internal:5195/api/public/sign/token/final`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/sign/token/pages
  * Node Name: `http://host.docker.internal:5195/api/public/sign/token/pages`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/sign/token/pages/
  * Node Name: `http://host.docker.internal:5195/api/public/sign/token/pages/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/sign/token/pages/10
  * Node Name: `http://host.docker.internal:5195/api/public/sign/token/pages/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/sign/token/pages/672916109934417693
  * Node Name: `http://host.docker.internal:5195/api/public/sign/token/pages/672916109934417693`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/push
  * Node Name: `http://host.docker.internal:5195/api/push`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/push/
  * Node Name: `http://host.docker.internal:5195/api/push/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/push/337010536200004370
  * Node Name: `http://host.docker.internal:5195/api/push/337010536200004370`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit
  * Node Name: `http://host.docker.internal:5195/api/recruit`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/
  * Node Name: `http://host.docker.internal:5195/api/recruit/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/976609968773822218
  * Node Name: `http://host.docker.internal:5195/api/recruit/976609968773822218`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/applicants
  * Node Name: `http://host.docker.internal:5195/api/recruit/applicants`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/applicants%3Fq=&stage=&vacancy_id=&source=&pool=&limit=200&offset=0
  * Node Name: `http://host.docker.internal:5195/api/recruit/applicants (limit,offset,pool,q,source,stage,vacancy_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/applicants/10
  * Node Name: `http://host.docker.internal:5195/api/recruit/applicants/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/applicants/10/7903851365160215912
  * Node Name: `http://host.docker.internal:5195/api/recruit/applicants/10/7903851365160215912`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/applicants/10/files
  * Node Name: `http://host.docker.internal:5195/api/recruit/applicants/10/files`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/applicants/10/files/10
  * Node Name: `http://host.docker.internal:5195/api/recruit/applicants/10/files/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/applicants/10/files/848690853280318786
  * Node Name: `http://host.docker.internal:5195/api/recruit/applicants/10/files/848690853280318786`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/applicants/6434595062610308749
  * Node Name: `http://host.docker.internal:5195/api/recruit/applicants/6434595062610308749`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/applicants/check%3Fphone=9999999999&email=zaproxy@example.com
  * Node Name: `http://host.docker.internal:5195/api/recruit/applicants/check (email,phone)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/applications
  * Node Name: `http://host.docker.internal:5195/api/recruit/applications`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/applications/10
  * Node Name: `http://host.docker.internal:5195/api/recruit/applications/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/applications/10/3654197543889547422
  * Node Name: `http://host.docker.internal:5195/api/recruit/applications/10/3654197543889547422`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/applications/6800667478694228693
  * Node Name: `http://host.docker.internal:5195/api/recruit/applications/6800667478694228693`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/branding
  * Node Name: `http://host.docker.internal:5195/api/recruit/branding`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/branding/
  * Node Name: `http://host.docker.internal:5195/api/recruit/branding/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/branding/10
  * Node Name: `http://host.docker.internal:5195/api/recruit/branding/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/branding/10/
  * Node Name: `http://host.docker.internal:5195/api/recruit/branding/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/branding/10/7491807230593590524
  * Node Name: `http://host.docker.internal:5195/api/recruit/branding/10/7491807230593590524`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/branding/8391956597529241498
  * Node Name: `http://host.docker.internal:5195/api/recruit/branding/8391956597529241498`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/5159279108896389324
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/5159279108896389324`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/accounts
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/accounts`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/accounts%3Fentity_id=
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/accounts (entity_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/accounts/95518439526692480
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/accounts/95518439526692480`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/accounts/channel
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/accounts/channel`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/accounts/channel/2386347662205940516
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/accounts/channel/2386347662205940516`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/mail
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/mail`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/mail%3Fstatus=&limit=200
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/mail (limit,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/mail/7351863625796182871
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/mail/7351863625796182871`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/posts
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/posts`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/posts/
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/posts/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/posts/10
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/posts/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/posts/10/7235924182548588745
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/posts/10/7235924182548588745`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/posts/10/kit
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/posts/10/kit`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/posts/1264085949220374625
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/posts/1264085949220374625`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/referrals
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/referrals`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/referrals%3Fstatus=&vacancy_id=
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/referrals (status,vacancy_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/referrals/10
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/referrals/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/referrals/10/
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/referrals/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/referrals/10/8425137199262895712
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/referrals/10/8425137199262895712`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/referrals/4126589987632028203
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/referrals/4126589987632028203`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/vacancies
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/vacancies`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/vacancies/
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/vacancies/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/vacancies/10
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/vacancies/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/vacancies/10/
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/vacancies/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/vacancies/10/4244426780986486627
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/vacancies/10/4244426780986486627`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/vacancies/10/posts
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/vacancies/10/posts`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/vacancies/7491065475056480230
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/vacancies/7491065475056480230`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/conversations
  * Node Name: `http://host.docker.internal:5195/api/recruit/conversations`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/conversations%3Fq=&needs_hr=&visitors=false&limit=100
  * Node Name: `http://host.docker.internal:5195/api/recruit/conversations (limit,needs_hr,q,visitors)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/conversations/10
  * Node Name: `http://host.docker.internal:5195/api/recruit/conversations/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/conversations/10/2441274717618915943
  * Node Name: `http://host.docker.internal:5195/api/recruit/conversations/10/2441274717618915943`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/conversations/5199529845650756951
  * Node Name: `http://host.docker.internal:5195/api/recruit/conversations/5199529845650756951`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/conversations/count
  * Node Name: `http://host.docker.internal:5195/api/recruit/conversations/count`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/conversations/sessions
  * Node Name: `http://host.docker.internal:5195/api/recruit/conversations/sessions`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/conversations/sessions/10
  * Node Name: `http://host.docker.internal:5195/api/recruit/conversations/sessions/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/conversations/sessions/10/6499494556293394774
  * Node Name: `http://host.docker.internal:5195/api/recruit/conversations/sessions/10/6499494556293394774`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/conversations/sessions/8235171708716122971
  * Node Name: `http://host.docker.internal:5195/api/recruit/conversations/sessions/8235171708716122971`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews%3Ffrom=&to=&mine=false&vacancy_id=&application_id=&status=
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews (application_id,from,mine,status,to,vacancy_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/10
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/10/6244274381180533638
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/10/6244274381180533638`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/10/scorecard
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/10/scorecard`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/2289710134212325038
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/2289710134212325038`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/applications
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/applications`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/applications/10
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/applications/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/applications/10/
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/applications/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/applications/10/3886931609800788683
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/applications/10/3886931609800788683`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/applications/10/panel
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/applications/10/panel`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/applications/5000936071117920060
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/applications/5000936071117920060`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/drive-tokens
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/drive-tokens`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/drive-tokens/3030677169845172802
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/drive-tokens/3030677169845172802`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/drives
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/drives`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/drives%3Fstatus=&from=
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/drives (from,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/drives/10
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/drives/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/drives/10/4940328266038343830
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/drives/10/4940328266038343830`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/drives/10/queue
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/drives/10/queue`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/drives/2474842410810051223
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/drives/2474842410810051223`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/slots
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/slots`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/slots%3Fvacancy_id=&round_no=&from=&to=&open_only=false
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/slots (from,open_only,round_no,to,vacancy_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/slots/120815079291219150
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/slots/120815079291219150`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/lookups
  * Node Name: `http://host.docker.internal:5195/api/recruit/lookups`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/pool
  * Node Name: `http://host.docker.internal:5195/api/recruit/pool`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/pool/
  * Node Name: `http://host.docker.internal:5195/api/recruit/pool/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/pool/1869753268433360068
  * Node Name: `http://host.docker.internal:5195/api/recruit/pool/1869753268433360068`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/reports
  * Node Name: `http://host.docker.internal:5195/api/recruit/reports`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/reports/
  * Node Name: `http://host.docker.internal:5195/api/recruit/reports/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/reports/5687377403059546489
  * Node Name: `http://host.docker.internal:5195/api/recruit/reports/5687377403059546489`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/reports/cost%3Fvacancy_id=&entity_id=&from=&to=&format=json
  * Node Name: `http://host.docker.internal:5195/api/recruit/reports/cost (entity_id,format,from,to,vacancy_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/reports/funnel%3Fvacancy_id=&entity_id=&from=&to=&format=json
  * Node Name: `http://host.docker.internal:5195/api/recruit/reports/funnel (entity_id,format,from,to,vacancy_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/reports/interviewers%3Fvacancy_id=&entity_id=&from=&to=&format=json
  * Node Name: `http://host.docker.internal:5195/api/recruit/reports/interviewers (entity_id,format,from,to,vacancy_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/reports/offers%3Fvacancy_id=&entity_id=&from=&to=&format=json
  * Node Name: `http://host.docker.internal:5195/api/recruit/reports/offers (entity_id,format,from,to,vacancy_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/reports/sources%3Fvacancy_id=&entity_id=&from=&to=&format=json
  * Node Name: `http://host.docker.internal:5195/api/recruit/reports/sources (entity_id,format,from,to,vacancy_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/reports/time-to-hire%3Fvacancy_id=&entity_id=&from=&to=&format=json
  * Node Name: `http://host.docker.internal:5195/api/recruit/reports/time-to-hire (entity_id,format,from,to,vacancy_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/requisitions
  * Node Name: `http://host.docker.internal:5195/api/recruit/requisitions`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/requisitions%3Fstatus=&mine=false
  * Node Name: `http://host.docker.internal:5195/api/recruit/requisitions (mine,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/requisitions/10
  * Node Name: `http://host.docker.internal:5195/api/recruit/requisitions/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/requisitions/10/538096065910913712
  * Node Name: `http://host.docker.internal:5195/api/recruit/requisitions/10/538096065910913712`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/requisitions/293017725122396072
  * Node Name: `http://host.docker.internal:5195/api/recruit/requisitions/293017725122396072`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/settings
  * Node Name: `http://host.docker.internal:5195/api/recruit/settings`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/templates
  * Node Name: `http://host.docker.internal:5195/api/recruit/templates`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/templates%3Factive=&designation=
  * Node Name: `http://host.docker.internal:5195/api/recruit/templates (active,designation)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/templates/10
  * Node Name: `http://host.docker.internal:5195/api/recruit/templates/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/templates/10/2546058647453399759
  * Node Name: `http://host.docker.internal:5195/api/recruit/templates/10/2546058647453399759`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/templates/1593376662738627546
  * Node Name: `http://host.docker.internal:5195/api/recruit/templates/1593376662738627546`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/vacancies
  * Node Name: `http://host.docker.internal:5195/api/recruit/vacancies`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/vacancies%3Fstatus=&q=&location_id=
  * Node Name: `http://host.docker.internal:5195/api/recruit/vacancies (location_id,q,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/vacancies/10
  * Node Name: `http://host.docker.internal:5195/api/recruit/vacancies/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/vacancies/10/3645533715255828806
  * Node Name: `http://host.docker.internal:5195/api/recruit/vacancies/10/3645533715255828806`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/vacancies/10/band
  * Node Name: `http://host.docker.internal:5195/api/recruit/vacancies/10/band`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/vacancies/10/pipeline
  * Node Name: `http://host.docker.internal:5195/api/recruit/vacancies/10/pipeline`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/vacancies/7919878551655476193
  * Node Name: `http://host.docker.internal:5195/api/recruit/vacancies/7919878551655476193`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder
  * Node Name: `http://host.docker.internal:5195/api/report-builder`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/
  * Node Name: `http://host.docker.internal:5195/api/report-builder/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/3149426680242548619
  * Node Name: `http://host.docker.internal:5195/api/report-builder/3149426680242548619`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/builtin
  * Node Name: `http://host.docker.internal:5195/api/report-builder/builtin`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/builtin/
  * Node Name: `http://host.docker.internal:5195/api/report-builder/builtin/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/builtin/2693206069159074176
  * Node Name: `http://host.docker.internal:5195/api/report-builder/builtin/2693206069159074176`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/builtin/key
  * Node Name: `http://host.docker.internal:5195/api/report-builder/builtin/key`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/builtin/key/
  * Node Name: `http://host.docker.internal:5195/api/report-builder/builtin/key/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/builtin/key/5883984601778301402
  * Node Name: `http://host.docker.internal:5195/api/report-builder/builtin/key/5883984601778301402`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/builtin/key/components%3Ffrom=&to=
  * Node Name: `http://host.docker.internal:5195/api/report-builder/builtin/key/components (from,to)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/catalogue
  * Node Name: `http://host.docker.internal:5195/api/report-builder/catalogue`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/favourites/
  * Node Name: `http://host.docker.internal:5195/api/report-builder/favourites/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/favourites/2499684256965907020
  * Node Name: `http://host.docker.internal:5195/api/report-builder/favourites/2499684256965907020`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/library
  * Node Name: `http://host.docker.internal:5195/api/report-builder/library`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/reports/10
  * Node Name: `http://host.docker.internal:5195/api/report-builder/reports/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/reports/10/537011351987617336
  * Node Name: `http://host.docker.internal:5195/api/report-builder/reports/10/537011351987617336`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/reports/7137500527274341143
  * Node Name: `http://host.docker.internal:5195/api/report-builder/reports/7137500527274341143`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/runs
  * Node Name: `http://host.docker.internal:5195/api/report-builder/runs`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/runs%3Freport_id=&limit=50
  * Node Name: `http://host.docker.internal:5195/api/report-builder/runs (limit,report_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/runs/10
  * Node Name: `http://host.docker.internal:5195/api/report-builder/runs/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/runs/10/
  * Node Name: `http://host.docker.internal:5195/api/report-builder/runs/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/runs/10/4455307911779976607
  * Node Name: `http://host.docker.internal:5195/api/report-builder/runs/10/4455307911779976607`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/runs/10/download
  * Node Name: `http://host.docker.internal:5195/api/report-builder/runs/10/download`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/runs/8186220196367462219
  * Node Name: `http://host.docker.internal:5195/api/report-builder/runs/8186220196367462219`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/share-targets
  * Node Name: `http://host.docker.internal:5195/api/report-builder/share-targets`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/templates
  * Node Name: `http://host.docker.internal:5195/api/report-builder/templates`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/reports
  * Node Name: `http://host.docker.internal:5195/api/reports`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/reports/
  * Node Name: `http://host.docker.internal:5195/api/reports/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/reports/2850406654693076961
  * Node Name: `http://host.docker.internal:5195/api/reports/2850406654693076961`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/reports/runs
  * Node Name: `http://host.docker.internal:5195/api/reports/runs`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/reports/runs%3Flimit=50
  * Node Name: `http://host.docker.internal:5195/api/reports/runs (limit)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/reports/runs/10
  * Node Name: `http://host.docker.internal:5195/api/reports/runs/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/reports/runs/10/
  * Node Name: `http://host.docker.internal:5195/api/reports/runs/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/reports/runs/10/1279089585509950660
  * Node Name: `http://host.docker.internal:5195/api/reports/runs/10/1279089585509950660`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/reports/runs/10/download
  * Node Name: `http://host.docker.internal:5195/api/reports/runs/10/download`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/reports/runs/7638826762502205926
  * Node Name: `http://host.docker.internal:5195/api/reports/runs/7638826762502205926`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/reports/schedules
  * Node Name: `http://host.docker.internal:5195/api/reports/schedules`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/reports/schedules/10
  * Node Name: `http://host.docker.internal:5195/api/reports/schedules/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/reports/schedules/10/4035681712110402537
  * Node Name: `http://host.docker.internal:5195/api/reports/schedules/10/4035681712110402537`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/reports/schedules/3778540128008251138
  * Node Name: `http://host.docker.internal:5195/api/reports/schedules/3778540128008251138`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/reports/timesheet.xlsx%3Fstart=start&end=end&scope=all&scope_id=&scope_value=
  * Node Name: `http://host.docker.internal:5195/api/reports/timesheet.xlsx (end,scope,scope_id,scope_value,start)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/reviews
  * Node Name: `http://host.docker.internal:5195/api/reviews`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/reviews/
  * Node Name: `http://host.docker.internal:5195/api/reviews/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/reviews/8362549139878505412
  * Node Name: `http://host.docker.internal:5195/api/reviews/8362549139878505412`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/salary
  * Node Name: `http://host.docker.internal:5195/api/salary`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/salary/
  * Node Name: `http://host.docker.internal:5195/api/salary/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/salary/2945189498007096065
  * Node Name: `http://host.docker.internal:5195/api/salary/2945189498007096065`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/salary/catalogue
  * Node Name: `http://host.docker.internal:5195/api/salary/catalogue`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/salary/employees
  * Node Name: `http://host.docker.internal:5195/api/salary/employees`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/salary/employees/
  * Node Name: `http://host.docker.internal:5195/api/salary/employees/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/salary/employees/10
  * Node Name: `http://host.docker.internal:5195/api/salary/employees/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/salary/employees/10/2216007892215036185
  * Node Name: `http://host.docker.internal:5195/api/salary/employees/10/2216007892215036185`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/salary/employees/4190160302796516664
  * Node Name: `http://host.docker.internal:5195/api/salary/employees/4190160302796516664`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/salary/structures
  * Node Name: `http://host.docker.internal:5195/api/salary/structures`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/salary/structures%3Finclude_inactive=false
  * Node Name: `http://host.docker.internal:5195/api/salary/structures (include_inactive)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/salary/structures/6126000467082940621
  * Node Name: `http://host.docker.internal:5195/api/salary/structures/6126000467082940621`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/scim
  * Node Name: `http://host.docker.internal:5195/api/scim`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/scim/
  * Node Name: `http://host.docker.internal:5195/api/scim/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/scim/4718758073853846121
  * Node Name: `http://host.docker.internal:5195/api/scim/4718758073853846121`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/scim/v2
  * Node Name: `http://host.docker.internal:5195/api/scim/v2`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/scim/v2/
  * Node Name: `http://host.docker.internal:5195/api/scim/v2/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/scim/v2/8295782538380899979
  * Node Name: `http://host.docker.internal:5195/api/scim/v2/8295782538380899979`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/scim/v2/ResourceTypes
  * Node Name: `http://host.docker.internal:5195/api/scim/v2/ResourceTypes`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/scim/v2/ResourceTypes/1898252004734831003
  * Node Name: `http://host.docker.internal:5195/api/scim/v2/ResourceTypes/1898252004734831003`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/scim/v2/ResourceTypes/User
  * Node Name: `http://host.docker.internal:5195/api/scim/v2/ResourceTypes/User`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/scim/v2/Schemas
  * Node Name: `http://host.docker.internal:5195/api/scim/v2/Schemas`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/scim/v2/Schemas/1744557915403675780
  * Node Name: `http://host.docker.internal:5195/api/scim/v2/Schemas/1744557915403675780`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/scim/v2/Schemas/schema_id
  * Node Name: `http://host.docker.internal:5195/api/scim/v2/Schemas/schema_id`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/scim/v2/ServiceProviderConfig
  * Node Name: `http://host.docker.internal:5195/api/scim/v2/ServiceProviderConfig`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/scim/v2/Users
  * Node Name: `http://host.docker.internal:5195/api/scim/v2/Users`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/scim/v2/Users/8881455856052590708
  * Node Name: `http://host.docker.internal:5195/api/scim/v2/Users/8881455856052590708`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/scim/v2/Users/user_id
  * Node Name: `http://host.docker.internal:5195/api/scim/v2/Users/user_id`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/search%3Fq=%2522%253Bprint%2528chr%2528122%2529.chr%252897%2529.chr%2528112%2529.chr%252895%2529.chr%2528116%2529.chr%2528111%2529.chr%2528107%2529.chr%2528101%2529.chr%2528110%2529%2529%253B%2524var%253D%2522
  * Node Name: `http://host.docker.internal:5195/api/search (q)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security
  * Node Name: `http://host.docker.internal:5195/api/security`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls
  * Node Name: `http://host.docker.internal:5195/api/security-controls`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/7610659986303263461
  * Node Name: `http://host.docker.internal:5195/api/security-controls/7610659986303263461`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/attest
  * Node Name: `http://host.docker.internal:5195/api/security-controls/attest`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/attest/
  * Node Name: `http://host.docker.internal:5195/api/security-controls/attest/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/attest/1705257167464647430
  * Node Name: `http://host.docker.internal:5195/api/security-controls/attest/1705257167464647430`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/record.csv%3Fstart=&end=
  * Node Name: `http://host.docker.internal:5195/api/security-controls/record.csv (end,start)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/4011297954085682107
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/4011297954085682107`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/risks
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/risks`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/risks/4713008017613662001
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/risks/4713008017613662001`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10/4214066826131979191
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10/4214066826131979191`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10/file
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10/file`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/9117104315066103745
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/9117104315066103745`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/starter-pack
  * Node Name: `http://host.docker.internal:5195/api/security-controls/starter-pack`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/verify
  * Node Name: `http://host.docker.internal:5195/api/security-controls/verify`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/
  * Node Name: `http://host.docker.internal:5195/api/security/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/3278812893097872056
  * Node Name: `http://host.docker.internal:5195/api/security/3278812893097872056`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/accounts
  * Node Name: `http://host.docker.internal:5195/api/security/accounts`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/codes
  * Node Name: `http://host.docker.internal:5195/api/security/codes`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/devices/6937014258600517851
  * Node Name: `http://host.docker.internal:5195/api/security/devices/6937014258600517851`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/employees
  * Node Name: `http://host.docker.internal:5195/api/security/employees`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/employees/
  * Node Name: `http://host.docker.internal:5195/api/security/employees/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/employees/10
  * Node Name: `http://host.docker.internal:5195/api/security/employees/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/employees/10/6657187325839790141
  * Node Name: `http://host.docker.internal:5195/api/security/employees/10/6657187325839790141`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/employees/3981925708745340463
  * Node Name: `http://host.docker.internal:5195/api/security/employees/3981925708745340463`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/mfa
  * Node Name: `http://host.docker.internal:5195/api/security/mfa`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/mfa/
  * Node Name: `http://host.docker.internal:5195/api/security/mfa/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/mfa/3546366107060540351
  * Node Name: `http://host.docker.internal:5195/api/security/mfa/3546366107060540351`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/mfa/code
  * Node Name: `http://host.docker.internal:5195/api/security/mfa/code`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/mfa/code/
  * Node Name: `http://host.docker.internal:5195/api/security/mfa/code/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/mfa/code/4558222489848984702
  * Node Name: `http://host.docker.internal:5195/api/security/mfa/code/4558222489848984702`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/mfa/method
  * Node Name: `http://host.docker.internal:5195/api/security/mfa/method`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/mfa/method/
  * Node Name: `http://host.docker.internal:5195/api/security/mfa/method/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/mfa/method/5340534838291602696
  * Node Name: `http://host.docker.internal:5195/api/security/mfa/method/5340534838291602696`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/mfa/setup
  * Node Name: `http://host.docker.internal:5195/api/security/mfa/setup`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/mfa/setup/
  * Node Name: `http://host.docker.internal:5195/api/security/mfa/setup/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/mfa/setup/3559760924716810116
  * Node Name: `http://host.docker.internal:5195/api/security/mfa/setup/3559760924716810116`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/policy
  * Node Name: `http://host.docker.internal:5195/api/security/policy`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/sessions/5938677843327646537
  * Node Name: `http://host.docker.internal:5195/api/security/sessions/5938677843327646537`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/verify
  * Node Name: `http://host.docker.internal:5195/api/security/verify`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/verify/
  * Node Name: `http://host.docker.internal:5195/api/security/verify/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/verify/6168941491282352133
  * Node Name: `http://host.docker.internal:5195/api/security/verify/6168941491282352133`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shifts
  * Node Name: `http://host.docker.internal:5195/api/shifts`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shifts/8117041838058089716
  * Node Name: `http://host.docker.internal:5195/api/shifts/8117041838058089716`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shifts/assignments
  * Node Name: `http://host.docker.internal:5195/api/shifts/assignments`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shifts/assignments/2246815575002896761
  * Node Name: `http://host.docker.internal:5195/api/shifts/assignments/2246815575002896761`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shifts/employee
  * Node Name: `http://host.docker.internal:5195/api/shifts/employee`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shifts/employee/10%3Fdate=
  * Node Name: `http://host.docker.internal:5195/api/shifts/employee/10 (date)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shifts/employee/5133992108873393565
  * Node Name: `http://host.docker.internal:5195/api/shifts/employee/5133992108873393565`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shifts/roster
  * Node Name: `http://host.docker.internal:5195/api/shifts/roster`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shifts/roster%3Fstart=&days=7
  * Node Name: `http://host.docker.internal:5195/api/shifts/roster (days,start)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shifts/roster/7068225526609996499
  * Node Name: `http://host.docker.internal:5195/api/shifts/roster/7068225526609996499`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor
  * Node Name: `http://host.docker.internal:5195/api/shopfloor`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/5393139552454725420
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/5393139552454725420`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/canteen
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/canteen`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/canteen%3Fdate=date&meal=lunch
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/canteen (date,meal)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/canteen/8244371637140168562
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/canteen/8244371637140168562`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/canteen/month%3Fyear=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/canteen/month (month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/incidents
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/incidents`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/incidents%3Fstatus=
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/incidents (status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/incidents/853921684005418825
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/incidents/853921684005418825`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/lines
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/lines`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/lines/3178623154008027445
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/lines/3178623154008027445`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/piece-rates/3570684710267344962
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/piece-rates/3570684710267344962`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/ppe%3Femployee_id=
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/ppe (employee_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/production
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/production`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/production%3Fdate=date&line_id=
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/production (date,line_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/production/7200499913022134871
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/production/7200499913022134871`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/production/mine%3F=&month=10
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/production/mine (month)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/production/mine%3Fyear=http%253A%252F%252Fwww.google.com%252F&month=10
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/production/mine (month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/production/mine%3Fyear=10&=
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/production/mine (year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/safety
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/safety`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/skills/6185838730621594913
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/skills/6185838730621594913`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/skills/expiring%3Fdays=30
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/skills/expiring (days)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/skills/matrix%3Fline_id=
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/skills/matrix (line_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/staffing%3Fdate=&location_id=
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/staffing (date,location_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/sso
  * Node Name: `http://host.docker.internal:5195/api/sso`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/sso/
  * Node Name: `http://host.docker.internal:5195/api/sso/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/sso/10
  * Node Name: `http://host.docker.internal:5195/api/sso/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/sso/10/
  * Node Name: `http://host.docker.internal:5195/api/sso/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/sso/10/4248193428851834789
  * Node Name: `http://host.docker.internal:5195/api/sso/10/4248193428851834789`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/sso/10/start%3Fnext=&redirect_uri=
  * Node Name: `http://host.docker.internal:5195/api/sso/10/start (next,redirect_uri)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/sso/10/start%3Fnext=fwdAjdpMmvxgnNACPWqFoURGmsDboAqLePwjUEBWwCpMuSGElGOBpRODsCJwyYnPFsojZVaQQNBxcAMeXDYtPRvckQnoIucERvJjaaksintvghYPKvfenUCXTVsNZapvmiVVgCVUpqWYbSuqJlZoGdvMbEwIZuDMyGVlrbAUHyMvfjZWrrWQtepNuukdAsZmgDtZLrRlOSUvZcopGeXwFaidFhQRDbXvUQNCsDDbpuXUveLuORCswtmxiPGrFTSaTVfaKyKcYVnNCfELFKAQtNaRljuqwouVNxVtbJLOmDhZrkBUMnipthWSxXYdnuTufBdphklPqJIXHTyPcuEgAgWtLHryOXusGsNLsXtncDgJcnBQIAEdPfijupGonSOqxOcLwjUGVWKTJVFHWbwBouWoOcjLDCSUZhLcmOICucmEtWbvHEBMBEmeAuBSylOJBnTwXINUOhsfRbckhHRcNKjtvuFPPaVMeqPfYBZuDlDKqcqgyrbTcjsrkfuSNYGkaOVdMvDnLMCYeZyosFFhdiaZnGCnAPsIJEnFLTMZRywXoqbfJWmoBUrMtbXmrctMCvKbhvmhimQKRNywQUFySvmJANnlZkIROjMubTyrHaYbuTyyfOdbCQdHBtApvYvhruoZlfXCJJxBKeCCfJCDbBAasWSwtRuckyjmypAcnoaWqskDrtywBhVaveSCNVTHeKsTjMCRnPcrRoGoCAsVmNtUPVuhbQOPatsmBYQpLlInkYUdUAKtBAPfyZnxpFCMcmIrfWXuCCdsafXGHxZfUFWtnrToFSfFRTqSdmyPQceNYygmxwDrwQUCyVjBwlBwIgMEWCOgtHLVygoQenZvSXrmxSmmHockmtqodCEjDkDHvaHSWpmbbvHCxmApchFHwTiEgyMIlVUDOcxuIeQgEswXxMAyKIOkXqBDfVrBvUsyjGnfLJxnTpYCONGTULAWHqMOskAGpHBrQuNFlZDCkZnsyFvvCpgPkYdbNnRgMjCWlmlqiQoXiMrmifSZjIyrHyLQDPwmqnANcUyXjtkNMXJYtkIlHadqQKjPJPhrBYSrcFehNMUCZQAQKxrqVJdQLjpYTlXFtrNwvetKFLiJiEptligsoIpvYRPWHaBQEGgLvJBLJmYLadWvZJJDxPvhYxpmWSiuPOmjiiPbyBKomouXcKBTyFgFMYeStiBavoqyWMoGSKjoSuiKBlfAAAYpibEFcfKyQKmplIIErUsOgeoLYgwRNXXgxJPEBGfFgfmtqLHoLiQJgHSixnEDAJFwyDpeMUyGhsykWRhqEADhTPlEScONQxVMZWhqZuBiyQgMhQMQpSoVjjhTQMxnAKUqPUyOtWdshwIomvTpDbvreGMkaRtUpUDAnPqENkLRnWYDowAqmkIcWoAKuseqVnLogkbyjKSSiieYGPrYCsapogFNJTWsEkdNTxseWnbRyyXNAgxaeucbZqZCRrqtLFxrbeLGpxVLAoLrsHtlcosRqPuhsOZrbXaRbQwarcvaZRJpaeMdydRslEnlLPJHlqKBouRIsaRCgsycstWnGgZhOtfnGLOSeiUFgtMnwfqnDYEjsKYacWyFuLZAxfuLCfHTHCarXbPUsmdXcGwnaJDIKQseGBFAdEGudSVUKEBnDVLAjwxrhGBFKcvuEEwEAqtQkdTxcKaYnDoGRsPTTaIZOyvTAyDJJBTDNPkpsVJlTIjadRESSRXRHHGjqInHvDqmqOwUqMggVXDULiymuWilOxOmvtBSbBeksRBslAeLGMNHjjwHWerAGWvNqpGIFSOJemespLHjDasOIElKMymoHGhboSjIJGLDuRHPEqDDtJYhRhTTJkNKsnERCHuAduZCODkscrrIUjexmrTlWOawmOHXvPSSZKvMfUbdofVSNYoioJiGMutWpCYVoYHdbbAJLvjAXpcJkpAMewDRsLVGeYauiSvEeZLjTHZJUMReYnaXeBrYRiUUjfMMBwRsTYQaoNDicbGxMUYUDepxNPDIcpTPUqwTNxUBXKJSYSfpmZMunDZqdyPlfbJRiWhnYnrdOBOxcsQysaZZmTVwJDbhoINfDtvDOcIuvtqggaDPYiytNjUNUlwr&redirect_uri=
  * Node Name: `http://host.docker.internal:5195/api/sso/10/start (next,redirect_uri)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/sso/5118263801228777100
  * Node Name: `http://host.docker.internal:5195/api/sso/5118263801228777100`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/sso/admin
  * Node Name: `http://host.docker.internal:5195/api/sso/admin`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/sso/admin/
  * Node Name: `http://host.docker.internal:5195/api/sso/admin/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/sso/admin/1783032877186731142
  * Node Name: `http://host.docker.internal:5195/api/sso/admin/1783032877186731142`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/sso/admin/providers
  * Node Name: `http://host.docker.internal:5195/api/sso/admin/providers`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/sso/admin/providers/10
  * Node Name: `http://host.docker.internal:5195/api/sso/admin/providers/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/sso/admin/providers/10/3830683175272684369
  * Node Name: `http://host.docker.internal:5195/api/sso/admin/providers/10/3830683175272684369`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/sso/admin/providers/5218920935557063111
  * Node Name: `http://host.docker.internal:5195/api/sso/admin/providers/5218920935557063111`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/sso/admin/scim
  * Node Name: `http://host.docker.internal:5195/api/sso/admin/scim`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/sso/callback%3Fcode=&state=Oklahoma&error=&error_description=
  * Node Name: `http://host.docker.internal:5195/api/sso/callback (code,error,error_description,state)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `400`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/sso/callback%3Fcode=&state=PTSCJyqinCLLIIMqMSjmqpDlCifEmEugjsZelVFmkgbVnyZkpWcRNSdwlOLDJXcfBXJoFjYXrsgVgNvaQEGnvFCpwJUZHVDKFBtuNVOisLZgVAeOMPupnvxZbEARoYlJJhlTaNqTGkkCFtxIteDcYfqpeDPItjNAcvdChhTMWpfLSeZaAfPTVTdbknVBLFOdpDQCKASENaStqWjrgXlOTcFGFfOXaAbFAgLyBCtAgdNljThTTfZhjYyWcUZcLeuMSqXmrLkhyROHBeoxgXmyDODFiiToRlXAReLWfOIrofBgOdfKNUMCbSgWmuxZlOpHypIDDXdDKWkiNoZWNfyPIlMjUFrFQotffBreajFUjWPeeJylBmOEQfuiSqVXUbiHlbmADFlUqVxKRsVhLZXKDuCdnbfabtmtWudNkKaQYhwWrhbVXyEZluJroBEoYRmXoAQVaIKAXhJrvfLJDZvyLBMvwovPqsHavECjQaYDqZHdJAnJluYCvKMRTKAdvDCHZAXHwmwPOKShTIyeInIGYqDdmBmhfyOGJKUhgBgpGFORqBtdewqiXrjmKqLpaegiwfmrIcjENZOhMVFolsMtRqQMqMtIiDPaQfbGBdpMHjahlaZsmqbqXkgUoTyJjlCsapuLlemFOFXwhCtHFhhLbhoPCNphrWEfeqLKbAFYJcDGVpLnCukdpFGUtFrmRByNJSeQiIWlXkhPfuxQsTIBgCHaLdhZVZWZcMsdPDmdgqiUZGnatfEpbAVaHZqFGXCJMZmAGeZoYbCBcgllAnnMINBhsXQDsgOFvOZWeZJLfBLwaBWLHSxZkZnRFaUHktsVHkiYTlIogFCAGfZKIECsmXJtycPDacXRNqGHtfPWfTRUMnMKHiBwBoXtMHqKBKGSDVHjqFVQALLsWQaLNsCaCqxWiolNliRDyHEqXWlMqwCXAvdWJecxcpskIvTqUCkPEYRVAUlXXdhMxFcwGUtnQVrPajgufCHjwSkQmVDUPNOBosfQSRkvTlKJECsuMawudgXluTlcqNHUGwtrtcmZueFAWyxmdbdeSpeRJmdwAKKXBdoNAVrPqeWwAWXbRQnkxjVPbkABMrmFrKJkxvepbXPUBOmxrpiXJBuLOipvQVEnfhQcCjfNLhiaXktEvQDWvntaGGWqjvQqEIUDOhIhxtikEQqmeYJZJQssCynWwKQPebuJjLdNyiDBqkKXrlTZyVnqSkpbHmYDOKKwojgfZiOnMXmoiTwmKHuSQfcdjfQhGbnSkGLLivaIjCBOmukIQoxVcTrOZwMXdBTdIDGMdCvfdxRMbVLIgwVlABFMCqZHjlLtZqQapifTvnrBPCIfoWGfmwZOKOMniqgECkuaKYCkBnIhvAXtBWhReZamkccyteDIHjnvAwEglHvupunHnJYwBnslHXKwoEofvDRvyNlOGDRDxutDaEGBQRixkFpmOLZYKVgWVOjVUEmDhCSETNRGkFqjvUExPjoymabiqWbPQemmIvflsRfgmvjSPdtyLFmpmgObAECEtVoKCllTbJIBxqSFCQMyQKRqmngMqfVuRRStjsnbmpIrkLtZqopaRQLeBXieZomLvDBTHuiNNbZySPWTKQasWOTUJPneGYWixhEnZEGyrqokCKkOILDadLWrMTdFuZUGWlkUyUHruhRXxhIVmSGyNrluxetxsrQgpJrqpBeFNFSTcTDTiiXENmbncQyopMSKPCbbNvQIdfYoXuiJjyNZCeeydCrZSvoBoxIPcsEMXMDVJwpooMQiwSjUpcKVDLbDVmFxdIHpgGjixaMqjAyQvovEtbMJESpCIBStIVhKPaxDdBZBgtsujIjjGxAkgfEIwqtAVhSJLthVPKMpcthfgIBvKuwwTvlXDITnnWJSrYjRihWOTEjpaSZtHkYhWHaRuEvXyOcwBcBAfvfvsZqdrQqQinoBtXtJBmkybrqHcQaObKEMJvDikmcFGqeAJVfxeTasbFgZigTwqmqtTZwZLtMWJEYEDoFptXrwujEaLDsDyYTtcnmwUNcREXxljRUnIYdfjDgcnwZFDdVEUkoJEDtcRKRbRPnoRtlhQbutGkJZUuFUHYsbGkVAYvBR&error=&error_description=
  * Node Name: `http://host.docker.internal:5195/api/sso/callback (code,error,error_description,state)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/surveys
  * Node Name: `http://host.docker.internal:5195/api/surveys`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/surveys/
  * Node Name: `http://host.docker.internal:5195/api/surveys/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/surveys/10
  * Node Name: `http://host.docker.internal:5195/api/surveys/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/surveys/10%3Flang=en
  * Node Name: `http://host.docker.internal:5195/api/surveys/10 (lang)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/surveys/10/2086150866792211968
  * Node Name: `http://host.docker.internal:5195/api/surveys/10/2086150866792211968`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/surveys/9106204066834316139
  * Node Name: `http://host.docker.internal:5195/api/surveys/9106204066834316139`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/surveys/admin
  * Node Name: `http://host.docker.internal:5195/api/surveys/admin`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/surveys/admin/10
  * Node Name: `http://host.docker.internal:5195/api/surveys/admin/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/surveys/admin/10/8244160563407786615
  * Node Name: `http://host.docker.internal:5195/api/surveys/admin/10/8244160563407786615`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/surveys/admin/10/export
  * Node Name: `http://host.docker.internal:5195/api/surveys/admin/10/export`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/surveys/admin/10/results
  * Node Name: `http://host.docker.internal:5195/api/surveys/admin/10/results`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/surveys/admin/1848453562335179638
  * Node Name: `http://host.docker.internal:5195/api/surveys/admin/1848453562335179638`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/surveys/admin/templates
  * Node Name: `http://host.docker.internal:5195/api/surveys/admin/templates`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/surveys/me/8766054517050905733
  * Node Name: `http://host.docker.internal:5195/api/surveys/me/8766054517050905733`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system
  * Node Name: `http://host.docker.internal:5195/api/system`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/
  * Node Name: `http://host.docker.internal:5195/api/system/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/6293934852960036627
  * Node Name: `http://host.docker.internal:5195/api/system/6293934852960036627`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/admins
  * Node Name: `http://host.docker.internal:5195/api/system/admins`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/admins/10
  * Node Name: `http://host.docker.internal:5195/api/system/admins/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/admins/10/2598031564919444581
  * Node Name: `http://host.docker.internal:5195/api/system/admins/10/2598031564919444581`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/admins/5202433352820120199
  * Node Name: `http://host.docker.internal:5195/api/system/admins/5202433352820120199`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/audit%3Flimit=200
  * Node Name: `http://host.docker.internal:5195/api/system/audit (limit)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/auth
  * Node Name: `http://host.docker.internal:5195/api/system/auth`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/auth/
  * Node Name: `http://host.docker.internal:5195/api/system/auth/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/auth/5642376868825765097
  * Node Name: `http://host.docker.internal:5195/api/system/auth/5642376868825765097`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/companies
  * Node Name: `http://host.docker.internal:5195/api/system/companies`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/companies/2137076054974706198
  * Node Name: `http://host.docker.internal:5195/api/system/companies/2137076054974706198`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/countries
  * Node Name: `http://host.docker.internal:5195/api/system/countries`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/factories
  * Node Name: `http://host.docker.internal:5195/api/system/factories`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/factories%3Fcompany_id=
  * Node Name: `http://host.docker.internal:5195/api/system/factories (company_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/factories/148538532844104598
  * Node Name: `http://host.docker.internal:5195/api/system/factories/148538532844104598`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/me
  * Node Name: `http://host.docker.internal:5195/api/system/me`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/me/1988874354339826901
  * Node Name: `http://host.docker.internal:5195/api/system/me/1988874354339826901`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/me/app
  * Node Name: `http://host.docker.internal:5195/api/system/me/app`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/me/app/
  * Node Name: `http://host.docker.internal:5195/api/system/me/app/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/me/app/2851926120525145103
  * Node Name: `http://host.docker.internal:5195/api/system/me/app/2851926120525145103`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/roots
  * Node Name: `http://host.docker.internal:5195/api/system/roots`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/roots/10
  * Node Name: `http://host.docker.internal:5195/api/system/roots/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/roots/10/
  * Node Name: `http://host.docker.internal:5195/api/system/roots/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/roots/10/7279800014060294707
  * Node Name: `http://host.docker.internal:5195/api/system/roots/10/7279800014060294707`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/roots/2508635381726801559
  * Node Name: `http://host.docker.internal:5195/api/system/roots/2508635381726801559`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tasks
  * Node Name: `http://host.docker.internal:5195/api/tasks`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tasks%3Femployee_id=&status=
  * Node Name: `http://host.docker.internal:5195/api/tasks (employee_id,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tasks/10
  * Node Name: `http://host.docker.internal:5195/api/tasks/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tasks/10/9108305245960778613
  * Node Name: `http://host.docker.internal:5195/api/tasks/10/9108305245960778613`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tasks/8601277810544174619
  * Node Name: `http://host.docker.internal:5195/api/tasks/8601277810544174619`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax
  * Node Name: `http://host.docker.internal:5195/api/tax`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/
  * Node Name: `http://host.docker.internal:5195/api/tax/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/187872657532230023
  * Node Name: `http://host.docker.internal:5195/api/tax/187872657532230023`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/24q.csv%3Fquarter=10&fy=
  * Node Name: `http://host.docker.internal:5195/api/tax/24q.csv (fy,quarter)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/certificates
  * Node Name: `http://host.docker.internal:5195/api/tax/certificates`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/certificates%3Ftax_year=10
  * Node Name: `http://host.docker.internal:5195/api/tax/certificates (tax_year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/certificates/10
  * Node Name: `http://host.docker.internal:5195/api/tax/certificates/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/certificates/10/
  * Node Name: `http://host.docker.internal:5195/api/tax/certificates/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/certificates/10/3722474671964424864
  * Node Name: `http://host.docker.internal:5195/api/tax/certificates/10/3722474671964424864`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/certificates/10/file
  * Node Name: `http://host.docker.internal:5195/api/tax/certificates/10/file`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/certificates/1998560354521782019
  * Node Name: `http://host.docker.internal:5195/api/tax/certificates/1998560354521782019`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/cleartax-form16.xlsx%3Ffy=&entity_id=
  * Node Name: `http://host.docker.internal:5195/api/tax/cleartax-form16.xlsx (entity_id,fy)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/declarations
  * Node Name: `http://host.docker.internal:5195/api/tax/declarations`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/declarations%3Ffy=
  * Node Name: `http://host.docker.internal:5195/api/tax/declarations (fy)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/declarations/10
  * Node Name: `http://host.docker.internal:5195/api/tax/declarations/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/declarations/10/8584717169970345212
  * Node Name: `http://host.docker.internal:5195/api/tax/declarations/10/8584717169970345212`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/declarations/9151574686361697051
  * Node Name: `http://host.docker.internal:5195/api/tax/declarations/9151574686361697051`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/me%3Ffy=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/tax/me (fy)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/me/3940381193654502863
  * Node Name: `http://host.docker.internal:5195/api/tax/me/3940381193654502863`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/me/certificates/10
  * Node Name: `http://host.docker.internal:5195/api/tax/me/certificates/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/me/certificates/10/
  * Node Name: `http://host.docker.internal:5195/api/tax/me/certificates/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/me/certificates/10/5380084034067692024
  * Node Name: `http://host.docker.internal:5195/api/tax/me/certificates/10/5380084034067692024`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/me/certificates/10/file
  * Node Name: `http://host.docker.internal:5195/api/tax/me/certificates/10/file`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/me/certificates/5018012980820380610
  * Node Name: `http://host.docker.internal:5195/api/tax/me/certificates/5018012980820380610`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/me/proofs
  * Node Name: `http://host.docker.internal:5195/api/tax/me/proofs`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/me/proofs/7134663609680120501
  * Node Name: `http://host.docker.internal:5195/api/tax/me/proofs/7134663609680120501`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/me/statement.pdf%3Ffy=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/tax/me/statement.pdf (fy)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/proofs
  * Node Name: `http://host.docker.internal:5195/api/tax/proofs`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/proofs/
  * Node Name: `http://host.docker.internal:5195/api/tax/proofs/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/proofs/10
  * Node Name: `http://host.docker.internal:5195/api/tax/proofs/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/proofs/10/
  * Node Name: `http://host.docker.internal:5195/api/tax/proofs/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/proofs/10/6148134835522337188
  * Node Name: `http://host.docker.internal:5195/api/tax/proofs/10/6148134835522337188`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/proofs/10/file
  * Node Name: `http://host.docker.internal:5195/api/tax/proofs/10/file`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/proofs/8861687725966868276
  * Node Name: `http://host.docker.internal:5195/api/tax/proofs/8861687725966868276`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/rules%3Ffy=
  * Node Name: `http://host.docker.internal:5195/api/tax/rules (fy)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/settings
  * Node Name: `http://host.docker.internal:5195/api/tax/settings`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/statement
  * Node Name: `http://host.docker.internal:5195/api/tax/statement`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/statement/
  * Node Name: `http://host.docker.internal:5195/api/tax/statement/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/statement/10.pdf%3Ffy=
  * Node Name: `http://host.docker.internal:5195/api/tax/statement/10.pdf (fy)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/statement/1248586724838961469
  * Node Name: `http://host.docker.internal:5195/api/tax/statement/1248586724838961469`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/team
  * Node Name: `http://host.docker.internal:5195/api/team`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/team/
  * Node Name: `http://host.docker.internal:5195/api/team/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/team/1694891290347911963
  * Node Name: `http://host.docker.internal:5195/api/team/1694891290347911963`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/team/attendance%3Fmonth=10&year=10
  * Node Name: `http://host.docker.internal:5195/api/team/attendance (month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/team/leaves
  * Node Name: `http://host.docker.internal:5195/api/team/leaves`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/team/leaves/
  * Node Name: `http://host.docker.internal:5195/api/team/leaves/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/team/leaves/4848527351997713911
  * Node Name: `http://host.docker.internal:5195/api/team/leaves/4848527351997713911`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/team/leaves/pending
  * Node Name: `http://host.docker.internal:5195/api/team/leaves/pending`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/team/member
  * Node Name: `http://host.docker.internal:5195/api/team/member`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/team/member/
  * Node Name: `http://host.docker.internal:5195/api/team/member/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/team/member/10
  * Node Name: `http://host.docker.internal:5195/api/team/member/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/team/member/285195546955616519
  * Node Name: `http://host.docker.internal:5195/api/team/member/285195546955616519`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/team/members
  * Node Name: `http://host.docker.internal:5195/api/team/members`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/team/summary
  * Node Name: `http://host.docker.internal:5195/api/team/summary`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/team/tasks
  * Node Name: `http://host.docker.internal:5195/api/team/tasks`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/timeguard
  * Node Name: `http://host.docker.internal:5195/api/timeguard`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/timeguard/
  * Node Name: `http://host.docker.internal:5195/api/timeguard/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/timeguard/1157494937936368678
  * Node Name: `http://host.docker.internal:5195/api/timeguard/1157494937936368678`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/timeguard/exceptions%3Fstart=&end=&status=open&employee_id=
  * Node Name: `http://host.docker.internal:5195/api/timeguard/exceptions (employee_id,end,start,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/timeguard/summary
  * Node Name: `http://host.docker.internal:5195/api/timeguard/summary`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/timeguard/summary/7509246682295507220
  * Node Name: `http://host.docker.internal:5195/api/timeguard/summary/7509246682295507220`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/timesheets
  * Node Name: `http://host.docker.internal:5195/api/timesheets`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/timesheets%3Fyear=10&month=10&location_id=&department=&page=&size=50&q=
  * Node Name: `http://host.docker.internal:5195/api/timesheets (department,location_id,month,page,q,size,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/timesheets/7769468041673706381
  * Node Name: `http://host.docker.internal:5195/api/timesheets/7769468041673706381`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/v1
  * Node Name: `http://host.docker.internal:5195/api/v1`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/v1/
  * Node Name: `http://host.docker.internal:5195/api/v1/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/v1/8187209943747022137
  * Node Name: `http://host.docker.internal:5195/api/v1/8187209943747022137`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/v1/attendance%3Ffrom=from&to=to&limit=100&offset=0
  * Node Name: `http://host.docker.internal:5195/api/v1/attendance (from,limit,offset,to)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/v1/employees
  * Node Name: `http://host.docker.internal:5195/api/v1/employees`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/v1/employees%3Finclude_inactive=false&limit=100&offset=0
  * Node Name: `http://host.docker.internal:5195/api/v1/employees (include_inactive,limit,offset)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/v1/employees/4154341631328046175
  * Node Name: `http://host.docker.internal:5195/api/v1/employees/4154341631328046175`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/v1/leaves%3Ffrom=from&to=to&status=&limit=100&offset=0
  * Node Name: `http://host.docker.internal:5195/api/v1/leaves (from,limit,offset,status,to)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/v1/payroll%3Fyear=10&month=10&limit=100&offset=0
  * Node Name: `http://host.docker.internal:5195/api/v1/payroll (limit,month,offset,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/vault
  * Node Name: `http://host.docker.internal:5195/api/vault`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/vault/
  * Node Name: `http://host.docker.internal:5195/api/vault/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/vault/1064456971888257882
  * Node Name: `http://host.docker.internal:5195/api/vault/1064456971888257882`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/vault/documents
  * Node Name: `http://host.docker.internal:5195/api/vault/documents`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/vault/documents/
  * Node Name: `http://host.docker.internal:5195/api/vault/documents/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/vault/documents/10
  * Node Name: `http://host.docker.internal:5195/api/vault/documents/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/vault/documents/10/
  * Node Name: `http://host.docker.internal:5195/api/vault/documents/10/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/vault/documents/10/1305280015757691739
  * Node Name: `http://host.docker.internal:5195/api/vault/documents/10/1305280015757691739`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/vault/documents/10/file
  * Node Name: `http://host.docker.internal:5195/api/vault/documents/10/file`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/vault/documents/5847754595798152339
  * Node Name: `http://host.docker.internal:5195/api/vault/documents/5847754595798152339`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/vault/employees
  * Node Name: `http://host.docker.internal:5195/api/vault/employees`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/vault/employees/
  * Node Name: `http://host.docker.internal:5195/api/vault/employees/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/vault/employees/10
  * Node Name: `http://host.docker.internal:5195/api/vault/employees/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/vault/employees/7811057763153673115
  * Node Name: `http://host.docker.internal:5195/api/vault/employees/7811057763153673115`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/vault/me/8846112690840003075
  * Node Name: `http://host.docker.internal:5195/api/vault/me/8846112690840003075`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/vault/policies
  * Node Name: `http://host.docker.internal:5195/api/vault/policies`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/vault/policies/
  * Node Name: `http://host.docker.internal:5195/api/vault/policies/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/vault/policies/10/8931063332229556823
  * Node Name: `http://host.docker.internal:5195/api/vault/policies/10/8931063332229556823`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/vault/policies/10/file
  * Node Name: `http://host.docker.internal:5195/api/vault/policies/10/file`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/vault/policies/10/status
  * Node Name: `http://host.docker.internal:5195/api/vault/policies/10/status`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/vault/policies/8926582210933918385
  * Node Name: `http://host.docker.internal:5195/api/vault/policies/8926582210933918385`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/vault/preboarding
  * Node Name: `http://host.docker.internal:5195/api/vault/preboarding`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/vault/preboarding/
  * Node Name: `http://host.docker.internal:5195/api/vault/preboarding/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/vault/preboarding/10
  * Node Name: `http://host.docker.internal:5195/api/vault/preboarding/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/vault/preboarding/8969594635637642872
  * Node Name: `http://host.docker.internal:5195/api/vault/preboarding/8969594635637642872`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/vault/queue
  * Node Name: `http://host.docker.internal:5195/api/vault/queue`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/workflow
  * Node Name: `http://host.docker.internal:5195/api/workflow`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/workflow/
  * Node Name: `http://host.docker.internal:5195/api/workflow/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/workflow/8270180046992103936
  * Node Name: `http://host.docker.internal:5195/api/workflow/8270180046992103936`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/workflow/approvers
  * Node Name: `http://host.docker.internal:5195/api/workflow/approvers`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/workflow/automations
  * Node Name: `http://host.docker.internal:5195/api/workflow/automations`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/workflow/automations/10
  * Node Name: `http://host.docker.internal:5195/api/workflow/automations/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/workflow/automations/10/532056987175602667
  * Node Name: `http://host.docker.internal:5195/api/workflow/automations/10/532056987175602667`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/workflow/automations/10/runs
  * Node Name: `http://host.docker.internal:5195/api/workflow/automations/10/runs`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/workflow/automations/4273075310584213556
  * Node Name: `http://host.docker.internal:5195/api/workflow/automations/4273075310584213556`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/workflow/delegations
  * Node Name: `http://host.docker.internal:5195/api/workflow/delegations`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/workflow/delegations/2558551061847129954
  * Node Name: `http://host.docker.internal:5195/api/workflow/delegations/2558551061847129954`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/workflow/events
  * Node Name: `http://host.docker.internal:5195/api/workflow/events`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/workflow/sla
  * Node Name: `http://host.docker.internal:5195/api/workflow/sla`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/workflow/sla/8842717426950772896
  * Node Name: `http://host.docker.internal:5195/api/workflow/sla/8842717426950772896`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/iclock/
  * Node Name: `http://host.docker.internal:5195/iclock/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/iclock/2177705892363169701
  * Node Name: `http://host.docker.internal:5195/iclock/2177705892363169701`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/iclock/cdata%3FSN=
  * Node Name: `http://host.docker.internal:5195/iclock/cdata (SN)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `400`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benchmarks/sources/10
  * Node Name: `http://host.docker.internal:5195/api/benchmarks/sources/10 ()({is_active,ageing_pct})`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/goals/10/progress
  * Node Name: `http://host.docker.internal:5195/api/goals/10/progress ()({current_value})`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/goals/10/progress
  * Node Name: `http://host.docker.internal:5195/api/goals/10/progress ()({current_value})`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/one-on-ones/items/10
  * Node Name: `http://host.docker.internal:5195/api/one-on-ones/items/10 ()({done,text,owner_id})`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/one-on-ones/items/10
  * Node Name: `http://host.docker.internal:5195/api/one-on-ones/items/10 ()({done,text,owner_id})`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/scim/v2/Users/user_id
  * Node Name: `http://host.docker.internal:5195/api/scim/v2/Users/user_id`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("#set($engine=\"\")\n#set($proc=$engine.getClass().forName(\"java.lang.Runtime\").getRuntime().exec(\"sleep 15\"))\n#set($null=$proc.waitFor())\n${null}")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("#{%x(sleep 15)}")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("#{global.process.mainModule.require('child_process').execSync('sleep 15').toString()}")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("${@print(chr(122).chr(97).chr(112).chr(95).chr(116).chr(111).chr(107).chr(101).chr(110))}")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("${@print(chr(122).chr(97).chr(112).chr(95).chr(116).chr(111).chr(107).chr(101).chr(110))}\\")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("${__import__(\"subprocess\").check_output(\"sleep 15\", shell=True)}")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("'")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("'(")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("';print(chr(122).chr(97).chr(112).chr(95).chr(116).chr(111).chr(107).chr(101).chr(110));$var='")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("+response.write({0}*{1})+")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("2330932183231712238.owasp.org")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("5;URL='https://2330932183231712238.owasp.org'")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("5;URL='https://2330932183231712238.owasp.org/?John Doe'")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()(";")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()(";print(chr(122).chr(97).chr(112).chr(95).chr(116).chr(111).chr(107).chr(101).chr(110));")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("<!--")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("<!--#EXEC cmd=\"dir \\\"-->")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("<!--#EXEC cmd=\"ls /\"-->")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("<")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("<#assign ex=\"freemarker.template.utility.Execute\"?new()> ${ ex(\"sleep 15\") }")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("<%= global.process.mainModule.require('child_process').execSync('sleep 15').toString()%>")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("<%=%x(sleep 15)%>")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("<xsl:value-of select=\"document('http://host.docker.internal:22')\"/>")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("<xsl:value-of select=\"php:function('exec','erroneous_command 2>&amp;1')\"/>")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("<xsl:value-of select=\"system-property('xsl:vendor')\"/>")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("<xsl:value-of select=\"system-property('xsl:vendor')\"/><!--")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("<xsl:variable name=\"rtobject\" select=\"runtime:getRuntime()\"/>\n<xsl:variable name=\"process\" select=\"runtime:exec($rtobject,'erroneous_command')\"/>\n<xsl:variable name=\"waiting\" select=\"process:waitFor($process)\"/>\n<xsl:value-of select=\"$process\"/>")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("John Doe AND 1=1 -- ")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("John Doe AND 1=1")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("John Doe UNION ALL select NULL -- ")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("John Doe")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("John Doe' AND '1'='1")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("John Doe' AND '1'='1' -- ")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("John Doe' UNION ALL select NULL -- ")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("John Doe'")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("John Doe'(")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("John Doe') UNION ALL select NULL -- ")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("John Doe) UNION ALL select NULL -- ")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("John Doe;")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("John Doe\" AND \"1\"=\"1")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("John Doe\" AND \"1\"=\"1\" -- ")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("John Doe\" UNION ALL select NULL -- ")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("John Doe\"")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("Set-cookie: Tamper=fe1158a3-bb50-46f9-8d8a-f2afa066d631")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("URL='http://2330932183231712238.owasp.org'")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("ZAP %1!s%2!s%3!s%4!s%5!s%6!s%7!s%8!s%9!s%10!s%11!s%12!s%13!s%14!s%15!s%16!s%17!s%18!s%19!s%20!s%21!n%22!n%23!n%24!n%25!n%26!n%27!n%28!n%29!n%30!n%31!n%32!n%33!n%34!n%35!n%36!n%37!n%38!n%39!n%40!n\n")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("ZAP")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("ZAP%n%s%n%s%n%s%n%s%n%s%n%s%n%s%n%s%n%s%n%s%n%s%n%s%n%s%n%s%n%s%n%s%n%s%n%s%n%s%n%s\n")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("\"")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("\"'")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("\"+response.write(459,241*968,413)+\"")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("\"/><xsl:value-of select=\"system-property('xsl:vendor')\"/><!--")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("\";print(chr(122).chr(97).chr(112).chr(95).chr(116).chr(111).chr(107).chr(101).chr(110));$var=\"")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("\"><!--#EXEC cmd=\"dir \\\"--><")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("\"><!--#EXEC cmd=\"ls /\"--><")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("]]>")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("any?\nSet-cookie: Tamper=fe1158a3-bb50-46f9-8d8a-f2afa066d631")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("any?\r\nSet-cookie: Tamper=fe1158a3-bb50-46f9-8d8a-f2afa066d631")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("any?\r\nSet-cookie: Tamper=fe1158a3-bb50-46f9-8d8a-f2afa066d631\r\n")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("any\nSet-cookie: Tamper=fe1158a3-bb50-46f9-8d8a-f2afa066d631")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("any\r\nSet-cookie: Tamper=fe1158a3-bb50-46f9-8d8a-f2afa066d631")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("any\r\nSet-cookie: Tamper=fe1158a3-bb50-46f9-8d8a-f2afa066d631\r\n")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("http://\\2330932183231712238.owasp.org")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("http://www.google.com")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("http://www.google.com/")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("http://www.google.com/search?q=ZAP")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("http://www.google.com:80/")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("http://www.google.com:80/search?q=ZAP")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("https://2330932183231712238%2eowasp%2eorg")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("https://2330932183231712238.owasp.org")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("https://2330932183231712238.owasp.org/?John Doe")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("https://\\2330932183231712238.owasp.org")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("response.write(459,241*968,413)")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("system-property('xsl:vendor')/>")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("vlhPjJlKFoFtAwAZUoAKWtMlspjJdIpKIlVXKtgAkigECafKRyBcjjMqetlyPQNaMrFAsEBhpQIFOuRTchtAZxYoCjWcMeyTdjmMynGcULZxkvfMoFFjayjDnqxKftDplnveMuVTJNtURTthMXxoSGCmDegnGArEKHInRMQLUyiLicRBhcCQcdYjOgdkmCqIGWiUBVFNyxgmZXDbgyPbUVLaAPpeEDwjQeBnCiKfXxvALLaVNCqqDubuOUNwUPYMksBHABaOKfEQXkoHtwBAGgIjmYSGKDtSemlCFhtZnVSicODKUAQHkvnkXrGEnkVpILBhmLtChCRaNCUSZJiXvmBAeFbBsURLdmFEqXJtmYtNtVDrXECiSbJhLRuEsOMrfvDuQHmifELydbYxKeuHGopoeakfTeppXCFIxhaAuIvOqPwGktJZwJAHkjqZTHOjuIiptvhjgmLrTUoCcVbvMIZoULmfbyBoSMdBtLvgFAvPrsxlfypTCWoKmnbGnUX)`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("www.google.com")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("www.google.com/")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("www.google.com/search?q=ZAP")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("www.google.com:80/")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("www.google.com:80/search?q=ZAP")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("zj 6687*2855 zj")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("zj#set($x=9099*8810)${x}zj")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("zj#{8731*1126}zj")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("zj${8882*1514}zj")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("zj<%=4509*4686%>zj")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("zj<p th:text=\"${6604*5270}\"></p>zj")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("zj{#4291*3750}zj")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("zj{5285*6292}zj")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("zj{@2091*2801}zj")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("zj{@math key=\"2665\" method=\"multiply\" operand=\"9196\"/}zj")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("zj{{1719*9827}}zj")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("zj{{25030|add:47410}}zj")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("zj{{=2952*3729}}zj")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("zj{{print \"1706\" \"7292\"}}zj")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("{system(\"sleep 15\")}")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("{{= global.process.mainModule.require('child_process').execSync('sleep 15').toString() }}")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("{{\"\".__class__.__mro__[1].__subclasses__()[157].__repr__.__globals__.get(\"__builtins__\").get(\"__import__\")(\"subprocess\").check_output(\"sleep 15\")}}")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("{{__import__(\"subprocess\").check_output(\"sleep 15\", shell=True)}}")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10 ()("{{range.constructor(\"return eval(\\\"global.process.mainModule.require('child_process').execSync('sleep 15').toString()\\\")\")()}}")`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tasks/10/status
  * Node Name: `http://host.docker.internal:5195/api/tasks/10/status ()({status})`
  * Method: `PATCH`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/access-requests/10/approve
  * Node Name: `http://host.docker.internal:5195/api/access-requests/10/approve`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/access-requests/10/reject
  * Node Name: `http://host.docker.internal:5195/api/access-requests/10/reject`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/access-reviews
  * Node Name: `http://host.docker.internal:5195/api/access-reviews ()({"name":ZAP,"due_on":"1970-01-01"})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/access-reviews/10/cancel
  * Node Name: `http://host.docker.internal:5195/api/access-reviews/10/cancel`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/access-reviews/10/close
  * Node Name: `http://host.docker.internal:5195/api/access-reviews/10/close ()({force})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/access-reviews/items/10/decide
  * Node Name: `http://host.docker.internal:5195/api/access-reviews/items/10/decide ()({decision,change,note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `409`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/access-reviews/items/10/decide
  * Node Name: `http://host.docker.internal:5195/api/access-reviews/items/10/decide ()({decision,change,note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/advances/10/approve
  * Node Name: `http://host.docker.internal:5195/api/advances/10/approve ()({amount})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/advances/10/paid-outside
  * Node Name: `http://host.docker.internal:5195/api/advances/10/paid-outside ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/advances/10/reject
  * Node Name: `http://host.docker.internal:5195/api/advances/10/reject ()({reason})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/advances/me
  * Node Name: `http://host.docker.internal:5195/api/advances/me ()({amount,reason})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/advances/me/10/cancel
  * Node Name: `http://host.docker.internal:5195/api/advances/me/10/cancel`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agencies
  * Node Name: `http://host.docker.internal:5195/api/agencies ()({"contact_person":"John Doe","email":zaproxy@example.com,"phone":9999999999,"gstin":"John Doe","default_shift_id":10,"notes":"John Doe","licence_no":"John Doe","licence_expiry":"1970-01-01","service_charge_pct":1.2,"name":"ZAP"})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements
  * Node Name: `http://host.docker.internal:5195/api/agreements ()({"title":"John Doe","kind":"nda","template_id":10,"starter":"John Doe","html":"John Doe","entity_id":10,"fields":{"John Doe":"John Doe"},"signers":[{"party":"outside","role":"signer","employee_id":10,"candidate_id":10,"payee_id":10,"name":ZAP,"phone":9999999999,"email":zaproxy@example.com,"language":en,"boxes":["John Doe"]}],"order":"sequential","expires_in_days":10,"message":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"signer_download":t)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/10/cancel
  * Node Name: `http://host.docker.internal:5195/api/agreements/10/cancel ()({reason})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/10/estamp
  * Node Name: `http://host.docker.internal:5195/api/agreements/10/estamp ()(multipart:file)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/10/remind
  * Node Name: `http://host.docker.internal:5195/api/agreements/10/remind`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/10/send
  * Node Name: `http://host.docker.internal:5195/api/agreements/10/send`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/10/signers/10/replace
  * Node Name: `http://host.docker.internal:5195/api/agreements/10/signers/10/replace ()({"party":"outside","role":"signer","employee_id":10,"candidate_id":10,"payee_id":10,"name":ZAP,"phone":9999999999,"email":zaproxy@example.com,"language":en,"boxes":["John Doe"]})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/10/signers/10/resend
  * Node Name: `http://host.docker.internal:5195/api/agreements/10/signers/10/resend`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/check
  * Node Name: `http://host.docker.internal:5195/api/agreements/check ()(multipart:file)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/mine/10/decline
  * Node Name: `http://host.docker.internal:5195/api/agreements/mine/10/decline ()({reason})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/mine/10/decline
  * Node Name: `http://host.docker.internal:5195/api/agreements/mine/10/decline ()({reason})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/mine/10/sign
  * Node Name: `http://host.docker.internal:5195/api/agreements/mine/10/sign ()({full_name,drawing,agree})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/mine/10/sign
  * Node Name: `http://host.docker.internal:5195/api/agreements/mine/10/sign ()({full_name,drawing,agree})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/pdf
  * Node Name: `http://host.docker.internal:5195/api/agreements/pdf ()(multipart:file,title,kind,entity_id)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/send-many
  * Node Name: `http://host.docker.internal:5195/api/agreements/send-many ()({"title":"John Doe","kind":"nda","template_id":10,"starter":"John Doe","entity_id":10,"fields":{"John Doe":"John Doe"},"employee_ids":[10],"department":"John Doe","location_id":10,"company_signer_id":10,"order":"sequential","expires_in_days":10,"message":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"signer_download":true})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/templates
  * Node Name: `http://host.docker.internal:5195/api/agreements/templates ()({"name":ZAP,"kind":"nda","html":"John Doe","entity_id":10,"starter":"John Doe","is_active":true})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/ai/test
  * Node Name: `http://host.docker.internal:5195/api/ai/test`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/ai/traces/trace_id/eval-case
  * Node Name: `http://host.docker.internal:5195/api/ai/traces/trace_id/eval-case ()({expect_tools:[],must_include:[],note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/alerts/run
  * Node Name: `http://host.docker.internal:5195/api/alerts/run`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/assets
  * Node Name: `http://host.docker.internal:5195/api/assets ()({"category_id":10,"tag":"John Doe","name":ZAP,"serial":"John Doe","location_id":10,"purchase_date":"John Doe","cost":1.2,"supplier":"John Doe","invoice_no":"John Doe","warranty_end":"John Doe","amc_end":"John Doe","condition":"John Doe","notes":"John Doe"})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/assets/10/acknowledge
  * Node Name: `http://host.docker.internal:5195/api/assets/10/acknowledge`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/assets/10/assign
  * Node Name: `http://host.docker.internal:5195/api/assets/10/assign ()({employee_id,expected_return,note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/assets/10/assign
  * Node Name: `http://host.docker.internal:5195/api/assets/10/assign ()({employee_id,expected_return,note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/assets/10/found
  * Node Name: `http://host.docker.internal:5195/api/assets/10/found ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/assets/10/found
  * Node Name: `http://host.docker.internal:5195/api/assets/10/found ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/assets/10/lost
  * Node Name: `http://host.docker.internal:5195/api/assets/10/lost ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/assets/10/lost
  * Node Name: `http://host.docker.internal:5195/api/assets/10/lost ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/assets/10/repair
  * Node Name: `http://host.docker.internal:5195/api/assets/10/repair ()({vendor,note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/assets/10/repair
  * Node Name: `http://host.docker.internal:5195/api/assets/10/repair ()({vendor,note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/assets/10/repair-back
  * Node Name: `http://host.docker.internal:5195/api/assets/10/repair-back ()({cost,condition,note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/assets/10/repair-back
  * Node Name: `http://host.docker.internal:5195/api/assets/10/repair-back ()({cost,condition,note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/assets/10/retire
  * Node Name: `http://host.docker.internal:5195/api/assets/10/retire ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/assets/10/retire
  * Node Name: `http://host.docker.internal:5195/api/assets/10/retire ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/assets/10/return
  * Node Name: `http://host.docker.internal:5195/api/assets/10/return ()({condition,to,note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/assets/10/return
  * Node Name: `http://host.docker.internal:5195/api/assets/10/return ()({condition,to,note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/assets/categories
  * Node Name: `http://host.docker.internal:5195/api/assets/categories ()({"name":ZAP,"prefix":"John Doe","life_years":1.2,"owners":[10],"is_active":true})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/attendance/corrections
  * Node Name: `http://host.docker.internal:5195/api/attendance/corrections ()({date,login_time,lunch_time,logout_time,reason})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/attendance/corrections/10/approve
  * Node Name: `http://host.docker.internal:5195/api/attendance/corrections/10/approve ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/attendance/corrections/10/cancel
  * Node Name: `http://host.docker.internal:5195/api/attendance/corrections/10/cancel`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/attendance/corrections/10/reject
  * Node Name: `http://host.docker.internal:5195/api/attendance/corrections/10/reject ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/attendance/detected
  * Node Name: `http://host.docker.internal:5195/api/attendance/detected ()({"email":"zaproxy@example.com","name":ZAP,"user_id":"John Doe","confidence":1.2,"timestamp":"John Doe","seen_at":"John Doe","liveness":1.2,"camera_id":"John Doe","camera_name":"John Doe","photo":"John Doe"})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/attendance/log
  * Node Name: `http://host.docker.internal:5195/api/attendance/log ()({employee_name,employee_id,date,login_time,lunch_time,logout_time,active_minutes,idle_minutes,apps_used,is_holiday})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/attendance/log
  * Node Name: `http://host.docker.internal:5195/api/attendance/log ()({employee_name,employee_id,date,login_time,lunch_time,logout_time,active_minutes,idle_minutes,apps_used,is_holiday})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/change-password
  * Node Name: `http://host.docker.internal:5195/api/auth/change-password ()({current_password,new_password})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `400`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/change-password
  * Node Name: `http://host.docker.internal:5195/api/auth/change-password ()({current_password,new_password})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/code/choose
  * Node Name: `http://host.docker.internal:5195/api/auth/code/choose ()({choice_token,employee_id})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/code/choose
  * Node Name: `http://host.docker.internal:5195/api/auth/code/choose ()({choice_token,employee_id})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/code/send
  * Node Name: `http://host.docker.internal:5195/api/auth/code/send ()({login,purpose})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/code/send
  * Node Name: `http://host.docker.internal:5195/api/auth/code/send ()({login,purpose})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/code/verify
  * Node Name: `http://host.docker.internal:5195/api/auth/code/verify ()({login,purpose,code,mfa_code,recovery_code})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/login
  * Node Name: `http://host.docker.internal:5195/api/auth/login ()({email,password,device_token})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/login
  * Node Name: `http://host.docker.internal:5195/api/auth/login ()({email,password,device_token})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/mfa/challenge/method
  * Node Name: `http://host.docker.internal:5195/api/auth/mfa/challenge/method ()({mfa_token,method})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/mfa/setup/code/confirm
  * Node Name: `http://host.docker.internal:5195/api/auth/mfa/setup/code/confirm ()({mfa_token,channel,code,remember_device})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/mfa/setup/code/send
  * Node Name: `http://host.docker.internal:5195/api/auth/mfa/setup/code/send ()({mfa_token,channel})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/mfa/setup/confirm
  * Node Name: `http://host.docker.internal:5195/api/auth/mfa/setup/confirm ()({mfa_token,code,remember_device})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/mfa/setup/start
  * Node Name: `http://host.docker.internal:5195/api/auth/mfa/setup/start ()({mfa_token})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/mfa/verify
  * Node Name: `http://host.docker.internal:5195/api/auth/mfa/verify ()({mfa_token,code,recovery_code,remember_device,method})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/password-link/new
  * Node Name: `http://host.docker.internal:5195/api/auth/password-link/new ()({token})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/password-link/set
  * Node Name: `http://host.docker.internal:5195/api/auth/password-link/set ()({token,password})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/password-link/set
  * Node Name: `http://host.docker.internal:5195/api/auth/password-link/set ()({token,password})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/password/reset
  * Node Name: `http://host.docker.internal:5195/api/auth/password/reset ()({reset_token,new_password})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/password/reset
  * Node Name: `http://host.docker.internal:5195/api/auth/password/reset ()({reset_token,new_password})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/platform-session
  * Node Name: `http://host.docker.internal:5195/api/auth/platform-session ()({token})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/refresh
  * Node Name: `http://host.docker.internal:5195/api/auth/refresh ()({refresh_token})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/register
  * Node Name: `http://host.docker.internal:5195/api/auth/register ()({name,email,password,phone,department,designation,code})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/register/start
  * Node Name: `http://host.docker.internal:5195/api/auth/register/start ()({"email":"zaproxy@example.com","lang":en})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/awards
  * Node Name: `http://host.docker.internal:5195/api/awards ()({"name":ZAP,"location_id":10,"period":"John Doe"})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/awards/10/cancel
  * Node Name: `http://host.docker.internal:5195/api/awards/10/cancel`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/awards/10/nominations
  * Node Name: `http://host.docker.internal:5195/api/awards/10/nominations ()({nominee_id,reason})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/awards/10/nominations
  * Node Name: `http://host.docker.internal:5195/api/awards/10/nominations ()({nominee_id,reason})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/awards/10/winner
  * Node Name: `http://host.docker.internal:5195/api/awards/10/winner ()({nominee_id,citation})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benchmarks/offer-check
  * Node Name: `http://host.docker.internal:5195/api/benchmarks/offer-check ()({designation,location_id,grade_id,monthly,ctc_year})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benchmarks/offer-check
  * Node Name: `http://host.docker.internal:5195/api/benchmarks/offer-check ()({designation,location_id,grade_id,monthly,ctc_year})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benchmarks/sources
  * Node Name: `http://host.docker.internal:5195/api/benchmarks/sources ()(multipart:file,name,as_of,currency,basis,ageing_pct)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/cards/10/match
  * Node Name: `http://host.docker.internal:5195/api/benefits/cards/10/match ()({employee_id})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/cards/upload%3Fplan_id=10
  * Node Name: `http://host.docker.internal:5195/api/benefits/cards/upload (plan_id)(multipart:file)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/changes/10/approve
  * Node Name: `http://host.docker.internal:5195/api/benefits/changes/10/approve`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/changes/10/reject
  * Node Name: `http://host.docker.internal:5195/api/benefits/changes/10/reject ()({reason})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/endorsements/sent
  * Node Name: `http://host.docker.internal:5195/api/benefits/endorsements/sent ()({plan_id,year,month})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/enrol
  * Node Name: `http://host.docker.internal:5195/api/benefits/enrol ()({plan_id,action,reason,event,event_date,dependant_ids:[],top_up,document_id,note,employee_id,effective})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/enrol
  * Node Name: `http://host.docker.internal:5195/api/benefits/enrol ()({plan_id,action,reason,event,event_date,dependant_ids:[{}],top_up,document_id,note,employee_id,effective})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/me/changes
  * Node Name: `http://host.docker.internal:5195/api/benefits/me/changes ()({plan_id,action,reason,event,event_date,dependant_ids:[],top_up,document_id,note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/me/changes
  * Node Name: `http://host.docker.internal:5195/api/benefits/me/changes ()({plan_id,action,reason,event,event_date,dependant_ids:[{}],top_up,document_id,note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/me/changes
  * Node Name: `http://host.docker.internal:5195/api/benefits/me/changes ()({plan_id,action,reason,event,event_date,dependant_ids:[{}],top_up,document_id,note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/me/changes/10/cancel
  * Node Name: `http://host.docker.internal:5195/api/benefits/me/changes/10/cancel`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/me/dependants
  * Node Name: `http://host.docker.internal:5195/api/benefits/me/dependants ()({"name":ZAP,"relation":"John Doe","date_of_birth":"1970-01-01","gender":"John Doe","document_id":10,"is_active":true})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/me/preview
  * Node Name: `http://host.docker.internal:5195/api/benefits/me/preview ()({plan_id,dependant_ids:[],top_up})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/me/preview
  * Node Name: `http://host.docker.internal:5195/api/benefits/me/preview ()({plan_id,dependant_ids:[{}],top_up})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/me/preview
  * Node Name: `http://host.docker.internal:5195/api/benefits/me/preview ()({plan_id,dependant_ids:[{}],top_up})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/plans
  * Node Name: `http://host.docker.internal:5195/api/benefits/plans ()({"kind":"John Doe","name":ZAP,"insurer":"John Doe","policy_no":"John Doe","tpa_name":"John Doe","tpa_helpline":"John Doe","claim_url":"John Doe","valid_from":"1970-01-01","valid_to":"1970-01-01","window_from":"1970-01-01","window_to":"1970-01-01","cover_type":"John Doe","sum_insured":1.2,"ctc_multiple":1.2,"mandatory":true,"eligibility":{},"dependants":{},"premium":{},"top_ups":["John Doe"],"recovery":"John Doe","refund_on_exit":true,"join_days":10,"life_event_days":10,"entity_id":10,"file_layout":["John Do)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/plans/10/enrol-eligible
  * Node Name: `http://host.docker.internal:5195/api/benefits/plans/10/enrol-eligible`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/plans/10/renew
  * Node Name: `http://host.docker.internal:5195/api/benefits/plans/10/renew ()({"kind":"John Doe","name":ZAP,"insurer":"John Doe","policy_no":"John Doe","tpa_name":"John Doe","tpa_helpline":"John Doe","claim_url":"John Doe","valid_from":"1970-01-01","valid_to":"1970-01-01","window_from":"1970-01-01","window_to":"1970-01-01","cover_type":"John Doe","sum_insured":1.2,"ctc_multiple":1.2,"mandatory":true,"eligibility":{},"dependants":{},"premium":{},"top_ups":["John Doe"],"recovery":"John Doe","refund_on_exit":true,"join_days":10,"life_event_days":10,"entity_id":10,"file_layout":["John Do)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/billing/upgrade
  * Node Name: `http://host.docker.internal:5195/api/billing/upgrade ()({plan,period,note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/calendar-feeds
  * Node Name: `http://host.docker.internal:5195/api/calendar-feeds ()({kind})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/candidates
  * Node Name: `http://host.docker.internal:5195/api/candidates ()({"name":"ZAP","phone":"9999999999","email":zaproxy@example.com,"location_id":10,"department":"John Doe","designation":"John Doe","reporting_manager_id":10,"shift_id":10,"line_id":10,"employment_type":"full_time","pay_basis":"monthly","monthly_salary":1.2,"pay_rate":1.2,"salary_structure_id":10,"ctc_annual":1.2,"joining_date":"1970-01-01","source":"walk_in","referred_by_id":10,"agency_id":10,"rejoin_of_id":10,"language":"en","notes":"John Doe","internship_track":"intern","internship_end":"1970-01-01","mentor)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/candidates/10/appointment
  * Node Name: `http://host.docker.internal:5195/api/candidates/10/appointment`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/candidates/10/appointment/countersign
  * Node Name: `http://host.docker.internal:5195/api/candidates/10/appointment/countersign ()({drawing})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/candidates/10/drop
  * Node Name: `http://host.docker.internal:5195/api/candidates/10/drop ()({reason})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/candidates/10/hire
  * Node Name: `http://host.docker.internal:5195/api/candidates/10/hire`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/candidates/10/offer
  * Node Name: `http://host.docker.internal:5195/api/candidates/10/offer ()({note,expires_in_days})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/candidates/10/postpone
  * Node Name: `http://host.docker.internal:5195/api/candidates/10/postpone ()({joining_date,reason})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/candidates/10/preboarding/link%3Ffresh=false
  * Node Name: `http://host.docker.internal:5195/api/candidates/10/preboarding/link (fresh)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/candidates/10/preboarding/sections/key/return
  * Node Name: `http://host.docker.internal:5195/api/candidates/10/preboarding/sections/key/return ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/candidates/10/preboarding/sections/key/verify
  * Node Name: `http://host.docker.internal:5195/api/candidates/10/preboarding/sections/key/verify`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/cloud/bootstrap
  * Node Name: `http://host.docker.internal:5195/api/cloud/bootstrap`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/cloud/plan
  * Node Name: `http://host.docker.internal:5195/api/cloud/plan`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/challans
  * Node Name: `http://host.docker.internal:5195/api/compliance/challans ()(multipart:agency_id,year,month,kind,challan_no,amount,paid_on,file)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/deductions
  * Node Name: `http://host.docker.internal:5195/api/compliance/deductions ()({employee_id,year,month,kind,amount,note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/dues/10/challans
  * Node Name: `http://host.docker.internal:5195/api/compliance/dues/10/challans ()(multipart:amount,paid_on,reference,bsr_code,serial,note,file)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/loans
  * Node Name: `http://host.docker.internal:5195/api/compliance/loans ()({employee_id,kind,amount,instalment,start_year,start_month,reason})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/loans/10/cancel
  * Node Name: `http://host.docker.internal:5195/api/compliance/loans/10/cancel`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/minimum-wages
  * Node Name: `http://host.docker.internal:5195/api/compliance/minimum-wages ()({state,skill_grade,monthly,daily,effective_from,notes})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/pt-exemptions
  * Node Name: `http://host.docker.internal:5195/api/compliance/pt-exemptions ()({employee_id,reason,valid_from,valid_to,document_id,note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/rates
  * Node Name: `http://host.docker.internal:5195/api/compliance/rates ()({kind,state,effective_from,data:{John Doe},notes,source_url})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/rates-review
  * Node Name: `http://host.docker.internal:5195/api/compliance/rates-review ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/rates/10/confirm
  * Node Name: `http://host.docker.internal:5195/api/compliance/rates/10/confirm`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/settlements
  * Node Name: `http://host.docker.internal:5195/api/compliance/settlements ()({employee_id,last_working_day,reason,notice_shortfall_days,extra_items:[{label,amount}],notes})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/settlements/10/approve
  * Node Name: `http://host.docker.internal:5195/api/compliance/settlements/10/approve`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/settlements/preview
  * Node Name: `http://host.docker.internal:5195/api/compliance/settlements/preview ()({employee_id,last_working_day,reason,notice_shortfall_days,extra_items:[{label,amount}],notes})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/custom-fields
  * Node Name: `http://host.docker.internal:5195/api/custom-fields ()({entity,label,key,type,options:[],required,help,show_in_list,employee_editable,sort})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/departments
  * Node Name: `http://host.docker.internal:5195/api/departments ()({"name":"ZAP","code":"John Doe","description":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"head_id":10,"parent_id":10})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/departments/assign/10
  * Node Name: `http://host.docker.internal:5195/api/departments/assign/10 ()({department_id,team_id})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/departments/teams
  * Node Name: `http://host.docker.internal:5195/api/departments/teams ()({"name":"ZAP","department_id":10,"description":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"lead_id":10})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/biometric/import
  * Node Name: `http://host.docker.internal:5195/api/devices/biometric/import ()(multipart:file,machine_id)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/cameras
  * Node Name: `http://host.docker.internal:5195/api/devices/cameras ()({name,server_id,location_id,direction,url})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/cameras/10/retry
  * Node Name: `http://host.docker.internal:5195/api/devices/cameras/10/retry`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/cameras/import
  * Node Name: `http://host.docker.internal:5195/api/devices/cameras/import ()({server_id,location_id})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/check
  * Node Name: `http://host.docker.internal:5195/api/devices/check`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/servers
  * Node Name: `http://host.docker.internal:5195/api/devices/servers ()({name,url,api_key,location_ids:[]})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/servers
  * Node Name: `http://host.docker.internal:5195/api/devices/servers ()({name,url,api_key,location_ids:[{}]})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/servers/10/secret
  * Node Name: `http://host.docker.internal:5195/api/devices/servers/10/secret`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/unmatched/10/ignore
  * Node Name: `http://host.docker.internal:5195/api/devices/unmatched/10/ignore`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/unmatched/10/link
  * Node Name: `http://host.docker.internal:5195/api/devices/unmatched/10/link ()({employee_id})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/documents/10/archive
  * Node Name: `http://host.docker.internal:5195/api/documents/10/archive`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/documents/10/publish
  * Node Name: `http://host.docker.internal:5195/api/documents/10/publish`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/documents/10/revoke
  * Node Name: `http://host.docker.internal:5195/api/documents/10/revoke ()({reason})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/documents/10/sign
  * Node Name: `http://host.docker.internal:5195/api/documents/10/sign`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/documents/from-html
  * Node Name: `http://host.docker.internal:5195/api/documents/from-html ()({html})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/documents/generate
  * Node Name: `http://host.docker.internal:5195/api/documents/generate ()({"employee_id":10,"document_type":"John Doe","month":10,"year":10,"message":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"subject":Zaproxy dolore alias impedit expedita quisquam.,"note":"John Doe","remarks":"John Doe","position":"John Doe","start_date":"John Doe","new_position":"John Doe","effective_date":"John Doe","revised_salary":"John Doe","last_working_day":"John Doe"})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/employees
  * Node Name: `http://host.docker.internal:5195/api/employees ()({"name":"ZAP","email":"zaproxy@example.com","password":ZAP,"invite":false,"department":"John Doe","designation":"John Doe","monthly_salary":0.0,"role":"employee","phone":9999999999,"employment_type":"full_time","reporting_manager_id":10,"location_id":10,"agency_id":10,"pay_basis":"monthly","pay_rate":1.2,"division_id":10,"skill_grade":"unskilled","join_date":"1970-01-01","nationality":"John Doe","outdoor":false,"ramadan_hours":false,"device_user_id":"John Doe","multi_site":false,"line_id":10,"employee_code")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/employees/10/email
  * Node Name: `http://host.docker.internal:5195/api/employees/10/email ()({email})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/employees/10/invite
  * Node Name: `http://host.docker.internal:5195/api/employees/10/invite`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/employees/10/upload-document
  * Node Name: `http://host.docker.internal:5195/api/employees/10/upload-document ()(multipart:file,document_label)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/exits
  * Node Name: `http://host.docker.internal:5195/api/exits ()({employee_id,kind,reason,last_day,note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/exits/10/acknowledge
  * Node Name: `http://host.docker.internal:5195/api/exits/10/acknowledge ()({note,proposed_last_day})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/exits/10/acknowledge
  * Node Name: `http://host.docker.internal:5195/api/exits/10/acknowledge ()({note,proposed_last_day})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/exits/10/approve
  * Node Name: `http://host.docker.internal:5195/api/exits/10/approve ()({last_day,shortfall,note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/exits/10/cancel
  * Node Name: `http://host.docker.internal:5195/api/exits/10/cancel ()({reason})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/exits/10/end-access
  * Node Name: `http://host.docker.internal:5195/api/exits/10/end-access`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/exits/10/interview
  * Node Name: `http://host.docker.internal:5195/api/exits/10/interview ()({main_reason,ratings:{John Doe},would_return,comments,anonymous})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/exits/10/interview
  * Node Name: `http://host.docker.internal:5195/api/exits/10/interview ()({main_reason,ratings:{John Doe},would_return,comments,anonymous})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/exits/10/letters
  * Node Name: `http://host.docker.internal:5195/api/exits/10/letters`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/exits/10/settlement
  * Node Name: `http://host.docker.internal:5195/api/exits/10/settlement ()({override})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/exits/10/withdraw
  * Node Name: `http://host.docker.internal:5195/api/exits/10/withdraw ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/exits/10/withdraw
  * Node Name: `http://host.docker.internal:5195/api/exits/10/withdraw ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/exits/rehire/10
  * Node Name: `http://host.docker.internal:5195/api/exits/rehire/10 ()({join_date,location_id,designation,monthly_salary,probation,employee_code,confirm})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/exits/resign
  * Node Name: `http://host.docker.internal:5195/api/exits/resign ()({reason_code,reason,requested_last_day})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/claims
  * Node Name: `http://host.docker.internal:5195/api/expenses/claims ()({title,trip_id})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/claims/10/cancel
  * Node Name: `http://host.docker.internal:5195/api/expenses/claims/10/cancel`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `409`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/claims/10/hr/approve
  * Node Name: `http://host.docker.internal:5195/api/expenses/claims/10/hr/approve ()({note,lines:[{line_id,approved_amount,note}],pay_now})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/claims/10/hr/reject
  * Node Name: `http://host.docker.internal:5195/api/expenses/claims/10/hr/reject ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/claims/10/lines
  * Node Name: `http://host.docker.internal:5195/api/expenses/claims/10/lines ()({"date":"1970-01-01","category":"travel","description":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"merchant":"John Doe","amount":3,"currency":"John Doe","rate":1.2,"km":1.2,"vehicle":"car","days":10})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/claims/10/lines/10/receipt
  * Node Name: `http://host.docker.internal:5195/api/expenses/claims/10/lines/10/receipt ()(multipart:file)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/claims/10/manager/approve
  * Node Name: `http://host.docker.internal:5195/api/expenses/claims/10/manager/approve ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `409`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/claims/10/manager/approve
  * Node Name: `http://host.docker.internal:5195/api/expenses/claims/10/manager/approve ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/claims/10/pay-now
  * Node Name: `http://host.docker.internal:5195/api/expenses/claims/10/pay-now ()({pay_now})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/claims/10/reopen
  * Node Name: `http://host.docker.internal:5195/api/expenses/claims/10/reopen`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `409`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/claims/10/submit
  * Node Name: `http://host.docker.internal:5195/api/expenses/claims/10/submit ()({pay_now})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `409`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/scan-bill
  * Node Name: `http://host.docker.internal:5195/api/expenses/scan-bill ()(multipart:file,claim_id)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/travel
  * Node Name: `http://host.docker.internal:5195/api/expenses/travel ()({from_place,to_place,start_date,end_date,purpose,mode,estimated_cost,advance_amount})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/travel/10/advance-paid
  * Node Name: `http://host.docker.internal:5195/api/expenses/travel/10/advance-paid ()({amount})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/travel/10/advance-returned
  * Node Name: `http://host.docker.internal:5195/api/expenses/travel/10/advance-returned ()({amount})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/travel/10/cancel
  * Node Name: `http://host.docker.internal:5195/api/expenses/travel/10/cancel`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/travel/10/hr/approve
  * Node Name: `http://host.docker.internal:5195/api/expenses/travel/10/hr/approve ()({note,advance})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/travel/10/hr/reject
  * Node Name: `http://host.docker.internal:5195/api/expenses/travel/10/hr/reject ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/travel/10/manager/approve
  * Node Name: `http://host.docker.internal:5195/api/expenses/travel/10/manager/approve ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/travel/10/manager/approve
  * Node Name: `http://host.docker.internal:5195/api/expenses/travel/10/manager/approve ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/travel/10/recover
  * Node Name: `http://host.docker.internal:5195/api/expenses/travel/10/recover`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/face/cameras
  * Node Name: `http://host.docker.internal:5195/api/face/cameras ()({name,url})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/face/cameras/camera_id/retry
  * Node Name: `http://host.docker.internal:5195/api/face/cameras/camera_id/retry`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/face/checkin
  * Node Name: `http://host.docker.internal:5195/api/face/checkin ()(multipart:image,kind,lat,lng,accuracy,device_id,client_uuid,captured_at,sent_at)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/face/employees/10
  * Node Name: `http://host.docker.internal:5195/api/face/employees/10 ()(multipart:images,replace)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/face/employees/10/camera
  * Node Name: `http://host.docker.internal:5195/api/face/employees/10/camera ()({camera_id,replace})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feed/announcements
  * Node Name: `http://host.docker.internal:5195/api/feed/announcements ()(multipart:text,title,audience,pinned,whatsapp,image)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feed/comments/10/hide
  * Node Name: `http://host.docker.internal:5195/api/feed/comments/10/hide`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feed/comments/10/keep
  * Node Name: `http://host.docker.internal:5195/api/feed/comments/10/keep`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feed/comments/10/report
  * Node Name: `http://host.docker.internal:5195/api/feed/comments/10/report ()({reason,note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feed/comments/10/report
  * Node Name: `http://host.docker.internal:5195/api/feed/comments/10/report ()({reason,note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feed/comments/10/unhide
  * Node Name: `http://host.docker.internal:5195/api/feed/comments/10/unhide`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feed/posts/10/comments
  * Node Name: `http://host.docker.internal:5195/api/feed/posts/10/comments ()({text})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feed/posts/10/comments
  * Node Name: `http://host.docker.internal:5195/api/feed/posts/10/comments ()({text})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feed/posts/10/hide
  * Node Name: `http://host.docker.internal:5195/api/feed/posts/10/hide ()({reason,note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feed/posts/10/pin
  * Node Name: `http://host.docker.internal:5195/api/feed/posts/10/pin`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feed/posts/10/reactions
  * Node Name: `http://host.docker.internal:5195/api/feed/posts/10/reactions ()({kind})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feed/posts/10/unhide
  * Node Name: `http://host.docker.internal:5195/api/feed/posts/10/unhide`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feed/posts/10/unpin
  * Node Name: `http://host.docker.internal:5195/api/feed/posts/10/unpin`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feedback
  * Node Name: `http://host.docker.internal:5195/api/feedback ()({to_id,kind,text,value_tag,is_public,objective_id})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feedback/requests
  * Node Name: `http://host.docker.internal:5195/api/feedback/requests ()({"asked_id":10,"objective_id":10,"message":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feedback/requests/10/answer
  * Node Name: `http://host.docker.internal:5195/api/feedback/requests/10/answer ()({to_id,kind,text,value_tag,is_public,objective_id})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feedback/requests/10/answer
  * Node Name: `http://host.docker.internal:5195/api/feedback/requests/10/answer ()({to_id,kind,text,value_tag,is_public,objective_id})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feedback/requests/10/decline
  * Node Name: `http://host.docker.internal:5195/api/feedback/requests/10/decline`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/alerts/10/seen
  * Node Name: `http://host.docker.internal:5195/api/field/alerts/10/seen`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/consent
  * Node Name: `http://host.docker.internal:5195/api/field/consent ()({"version":10,"lang":en})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/consent/withdraw
  * Node Name: `http://host.docker.internal:5195/api/field/consent/withdraw`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `409`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/mileage
  * Node Name: `http://host.docker.internal:5195/api/field/mileage ()({day,km,vehicle})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/mileage
  * Node Name: `http://host.docker.internal:5195/api/field/mileage ()({day,km,vehicle})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/places
  * Node Name: `http://host.docker.internal:5195/api/field/places ()({"name":ZAP,"address":688 Zaproxy Ridge,"latitude":1.2,"longitude":1.2,"radius_m":10,"entity_id":10,"is_active":true})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/points
  * Node Name: `http://host.docker.internal:5195/api/field/points ()({points:[{lat,lng,accuracy,captured_at,client_uuid,mock,provider}]})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/points
  * Node Name: `http://host.docker.internal:5195/api/field/points ()({points:[{lat,lng,accuracy,captured_at,client_uuid,mock,provider}]})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/points/bg
  * Node Name: `http://host.docker.internal:5195/api/field/points/bg ()({points:[{lat,lng,accuracy,captured_at,client_uuid,mock,provider}],stopped})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/points/bg
  * Node Name: `http://host.docker.internal:5195/api/field/points/bg ()({points:[{lat,lng,accuracy,captured_at,client_uuid,mock,provider}],stopped})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/tracking/start
  * Node Name: `http://host.docker.internal:5195/api/field/tracking/start`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/visits/10/end
  * Node Name: `http://host.docker.internal:5195/api/field/visits/10/end ()(multipart:lat,lng,accuracy,note,photo)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/visits/10/end
  * Node Name: `http://host.docker.internal:5195/api/field/visits/10/end ()(multipart:lat,lng,accuracy,note,photo)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/visits/start
  * Node Name: `http://host.docker.internal:5195/api/field/visits/start ()(multipart:lat,lng,accuracy,place_id,place_name,address,new_place,note,client_uuid,photo)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/visits/start
  * Node Name: `http://host.docker.internal:5195/api/field/visits/start ()(multipart:lat,lng,accuracy,place_id,place_name,address,new_place,note,client_uuid,photo)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/zones
  * Node Name: `http://host.docker.internal:5195/api/field/zones ()({"name":ZAP,"latitude":1.2,"longitude":1.2,"radius_m":10,"entity_id":10,"is_active":true})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/material
  * Node Name: `http://host.docker.internal:5195/api/gate/material ()({kind,purpose,party,carrier,vehicle,expected_back,location_id,items:[{description,qty,unit,asset_id}]})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/material/10/approve
  * Node Name: `http://host.docker.internal:5195/api/gate/material/10/approve ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/material/10/approve
  * Node Name: `http://host.docker.internal:5195/api/gate/material/10/approve ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/material/10/back
  * Node Name: `http://host.docker.internal:5195/api/gate/material/10/back ()({items:{John Doe}})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/material/10/back
  * Node Name: `http://host.docker.internal:5195/api/gate/material/10/back ()({items:{John Doe}})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/material/10/cancel
  * Node Name: `http://host.docker.internal:5195/api/gate/material/10/cancel`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/material/10/out
  * Node Name: `http://host.docker.internal:5195/api/gate/material/10/out`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/material/10/reject
  * Node Name: `http://host.docker.internal:5195/api/gate/material/10/reject ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/material/10/reject
  * Node Name: `http://host.docker.internal:5195/api/gate/material/10/reject ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/passes
  * Node Name: `http://host.docker.internal:5195/api/gate/passes ()({kind,day,out_time,back_time,reason})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/passes/10/approve
  * Node Name: `http://host.docker.internal:5195/api/gate/passes/10/approve ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/passes/10/approve
  * Node Name: `http://host.docker.internal:5195/api/gate/passes/10/approve ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/passes/10/cancel
  * Node Name: `http://host.docker.internal:5195/api/gate/passes/10/cancel`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/passes/10/in
  * Node Name: `http://host.docker.internal:5195/api/gate/passes/10/in`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/passes/10/out
  * Node Name: `http://host.docker.internal:5195/api/gate/passes/10/out`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/passes/10/reject
  * Node Name: `http://host.docker.internal:5195/api/gate/passes/10/reject ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/passes/10/reject
  * Node Name: `http://host.docker.internal:5195/api/gate/passes/10/reject ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/visitors
  * Node Name: `http://host.docker.internal:5195/api/gate/visitors ()(multipart:location_id,name,host_id,phone,company,purpose,people,id_kind,id_last4,vehicle,photo)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/visitors
  * Node Name: `http://host.docker.internal:5195/api/gate/visitors ()(multipart:location_id,name,host_id,phone,company,purpose,people,id_kind,id_last4,vehicle,photo)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/visitors/10/allow
  * Node Name: `http://host.docker.internal:5195/api/gate/visitors/10/allow ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `409`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/visitors/10/allow
  * Node Name: `http://host.docker.internal:5195/api/gate/visitors/10/allow ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/visitors/10/cancel
  * Node Name: `http://host.docker.internal:5195/api/gate/visitors/10/cancel`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `409`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/visitors/10/decline
  * Node Name: `http://host.docker.internal:5195/api/gate/visitors/10/decline ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `409`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/visitors/10/decline
  * Node Name: `http://host.docker.internal:5195/api/gate/visitors/10/decline ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/visitors/10/in
  * Node Name: `http://host.docker.internal:5195/api/gate/visitors/10/in ()({badge,safety_ok,phone_ok,code})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/visitors/10/in
  * Node Name: `http://host.docker.internal:5195/api/gate/visitors/10/in ()({badge,safety_ok,phone_ok,code})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/visitors/10/out
  * Node Name: `http://host.docker.internal:5195/api/gate/visitors/10/out`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/visitors/code
  * Node Name: `http://host.docker.internal:5195/api/gate/visitors/code ()({location_id,code})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/visitors/code
  * Node Name: `http://host.docker.internal:5195/api/gate/visitors/code ()({location_id,code})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/visitors/invite
  * Node Name: `http://host.docker.internal:5195/api/gate/visitors/invite ()({name,phone,company,purpose,people,vehicle,location_id,expected_on})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/goals
  * Node Name: `http://host.docker.internal:5195/api/goals ()({"employee_id":10,"title":"John Doe","description":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"category":"performance","target_value":100.0,"unit":"John Doe","weight":1.0,"start_date":"1970-01-01","due_date":"1970-01-01"})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/employees/10/air-ticket
  * Node Name: `http://host.docker.internal:5195/api/gulf/employees/10/air-ticket ()({date,amount,note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/employees/10/allowances
  * Node Name: `http://host.docker.internal:5195/api/gulf/employees/10/allowances ()({kind,amount,effective_from,effective_to,note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/admin/categories
  * Node Name: `http://host.docker.internal:5195/api/help/admin/categories ()({"name":ZAP,"description":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"icon":"John Doe","owners":{},"response_hours":1.2,"resolution_hours":1.2,"is_active":true,"confidential":true,"sort":10,"i18n":{}})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/articles
  * Node Name: `http://host.docker.internal:5195/api/help/articles ()({title,body,category_id,status})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/articles/10/feedback
  * Node Name: `http://host.docker.internal:5195/api/help/articles/10/feedback ()({helpful})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/committee
  * Node Name: `http://host.docker.internal:5195/api/help/committee ()({member_id})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/deflect
  * Node Name: `http://host.docker.internal:5195/api/help/deflect ()({q,article_ids:[],category_id,helped})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/deflect
  * Node Name: `http://host.docker.internal:5195/api/help/deflect ()({q,article_ids:[{}],category_id,helped})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/suggest
  * Node Name: `http://host.docker.internal:5195/api/help/suggest ()({q,category_id,ai})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/tickets
  * Node Name: `http://host.docker.internal:5195/api/help/tickets ()(multipart:category_id,subject,description,priority,anonymous,files)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/tickets/10/assign
  * Node Name: `http://host.docker.internal:5195/api/help/tickets/10/assign ()({assignee_id})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/tickets/10/assign
  * Node Name: `http://host.docker.internal:5195/api/help/tickets/10/assign ()({assignee_id})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/tickets/10/messages
  * Node Name: `http://host.docker.internal:5195/api/help/tickets/10/messages ()(multipart:body,internal,files)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/tickets/10/messages
  * Node Name: `http://host.docker.internal:5195/api/help/tickets/10/messages ()(multipart:body,internal,files)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/tickets/10/rate
  * Node Name: `http://host.docker.internal:5195/api/help/tickets/10/rate ()({"rating":10,"comment":Zaproxy dolore alias impedit expedita quisquam.})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/tickets/10/status
  * Node Name: `http://host.docker.internal:5195/api/help/tickets/10/status ()({status,note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/tickets/10/status
  * Node Name: `http://host.docker.internal:5195/api/help/tickets/10/status ()({status,note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/hiring/check-pdf
  * Node Name: `http://host.docker.internal:5195/api/hiring/check-pdf ()(multipart:file)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/hiring/run
  * Node Name: `http://host.docker.internal:5195/api/hiring/run`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/hiring/seal
  * Node Name: `http://host.docker.internal:5195/api/hiring/seal ()(multipart:entity_id,password,file)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/hiring/tasks/10/retry
  * Node Name: `http://host.docker.internal:5195/api/hiring/tasks/10/retry`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/holidays
  * Node Name: `http://host.docker.internal:5195/api/holidays ()({date,name,location_id})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/hr-access-roles
  * Node Name: `http://host.docker.internal:5195/api/hr-access-roles ()({"name":"ZAP","description":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"areas":{"John Doe":"John Doe"},"switches":{"John Doe":true}})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/hr-policies
  * Node Name: `http://host.docker.internal:5195/api/hr-policies ()({policy_name,category,description,effective_date,is_active,resign_months})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/iclock/cdata%3FSN=&table=&Stamp=
  * Node Name: `http://host.docker.internal:5195/api/iclock/cdata (SN,Stamp,table)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `400`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/imports/faces
  * Node Name: `http://host.docker.internal:5195/api/imports/faces ()(multipart:file,replace)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/imports/kind
  * Node Name: `http://host.docker.internal:5195/api/imports/kind ()(multipart:file,mode)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/imports/kind/check
  * Node Name: `http://host.docker.internal:5195/api/imports/kind/check ()(multipart:file)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/api-keys
  * Node Name: `http://host.docker.internal:5195/api/integrations/api-keys ()({name,scopes:[]})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps ()({"kind":"John Doe","name":ZAP,"entity_id":10,"client_id":"John Doe","client_secret":"John Doe","data_centre":"John Doe","organization_id":"John Doe","sandbox":true,"tally_url":"John Doe","tally_company":"John Doe","tenant_id":"John Doe"})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/claims
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/claims ()({entity_id,year,month,again})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/connect
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/connect`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/disconnect
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/disconnect`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/post
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/post ()({entity_id,year,month,again})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/chat-channels
  * Node Name: `http://host.docker.internal:5195/api/integrations/chat-channels ()({"kind":"John Doe","name":ZAP,"url":https://zap.example.com,"events":["John Doe"],"is_active":true})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/chat-channels/10/test
  * Node Name: `http://host.docker.internal:5195/api/integrations/chat-channels/10/test`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/webhooks
  * Node Name: `http://host.docker.internal:5195/api/integrations/webhooks ()({name,url,events:[]})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/webhooks/10/test
  * Node Name: `http://host.docker.internal:5195/api/integrations/webhooks/10/test`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/internships
  * Node Name: `http://host.docker.internal:5195/api/internships ()({"employee_id":10,"track":"intern","start_date":"1970-01-01","end_date":"1970-01-01","mentor_id":10,"college":{"name":ZAP,"course":"John Doe","coordinator_name":"John Doe","coordinator_email":"John Doe"},"college_reports":false,"stipend":1.2,"trade":"John Doe","contract_no":"John Doe","note":"John Doe"})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/internships/10/complete
  * Node Name: `http://host.docker.internal:5195/api/internships/10/complete`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/internships/10/convert
  * Node Name: `http://host.docker.internal:5195/api/internships/10/convert ()({joining_date,designation,department,employment_type})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/internships/10/end
  * Node Name: `http://host.docker.internal:5195/api/internships/10/end ()({reason,certificate})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/internships/reviews/10
  * Node Name: `http://host.docker.internal:5195/api/internships/reviews/10 ()({"ratings":{"John Doe":"John Doe"},"goals":{},"comment":Zaproxy dolore alias impedit expedita quisquam.})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/internships/run
  * Node Name: `http://host.docker.internal:5195/api/internships/run`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/job-changes
  * Node Name: `http://host.docker.internal:5195/api/job-changes ()({employee_id,kind,effective_date,after:{John Doe},reason})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/job-changes
  * Node Name: `http://host.docker.internal:5195/api/job-changes ()({employee_id,kind,effective_date,after:{John Doe},reason})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/job-changes/10/approve
  * Node Name: `http://host.docker.internal:5195/api/job-changes/10/approve`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/job-changes/10/cancel
  * Node Name: `http://host.docker.internal:5195/api/job-changes/10/cancel`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/job-changes/10/reject
  * Node Name: `http://host.docker.internal:5195/api/job-changes/10/reject ()({reason,note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys
  * Node Name: `http://host.docker.internal:5195/api/journeys ()({employee_id,kind,template_id,anchor_date,buddy_id,note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys/10/cancel
  * Node Name: `http://host.docker.internal:5195/api/journeys/10/cancel ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys/run
  * Node Name: `http://host.docker.internal:5195/api/journeys/run`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys/tasks/10/done
  * Node Name: `http://host.docker.internal:5195/api/journeys/tasks/10/done ()({note,values:{John Doe}})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys/tasks/10/done
  * Node Name: `http://host.docker.internal:5195/api/journeys/tasks/10/done ()({note,values:{John Doe}})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys/tasks/10/file
  * Node Name: `http://host.docker.internal:5195/api/journeys/tasks/10/file ()(multipart:file)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys/tasks/10/reassign
  * Node Name: `http://host.docker.internal:5195/api/journeys/tasks/10/reassign ()({assignee_id})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys/tasks/10/reopen
  * Node Name: `http://host.docker.internal:5195/api/journeys/tasks/10/reopen`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys/tasks/10/skip
  * Node Name: `http://host.docker.internal:5195/api/journeys/tasks/10/skip ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys/tasks/10/skip
  * Node Name: `http://host.docker.internal:5195/api/journeys/tasks/10/skip ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys/templates
  * Node Name: `http://host.docker.internal:5195/api/journeys/templates ()({"kind":"onboarding","name":"ZAP","description":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"conditions":{"John Doe":"John Doe"},"is_active":true,"steps":[{"title":"John Doe","owner":"hr","offset_days":0,"required":true,"type":"checklist","help":"John Doe","config":{"John Doe":"John Doe"}}]})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys/templates/10/copy
  * Node Name: `http://host.docker.internal:5195/api/journeys/templates/10/copy`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/kiosk/identify
  * Node Name: `http://host.docker.internal:5195/api/kiosk/identify ()(multipart:image,lat,lng)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/kiosk/offline
  * Node Name: `http://host.docker.internal:5195/api/kiosk/offline ()(multipart:image,captured_at,sent_at,client_uuid,lat,lng,accuracy)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/kiosk/pair
  * Node Name: `http://host.docker.internal:5195/api/kiosk/pair ()({code})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/kiosk/punch
  * Node Name: `http://host.docker.internal:5195/api/kiosk/punch ()({ticket,kind,lat,lng,accuracy,client_uuid})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/kiosks
  * Node Name: `http://host.docker.internal:5195/api/kiosks ()({name,location_id})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/kiosks/10/code
  * Node Name: `http://host.docker.internal:5195/api/kiosks/10/code`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/kiosks/10/revoke
  * Node Name: `http://host.docker.internal:5195/api/kiosks/10/revoke`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/ai-questions
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/ai-questions ()({text,count,lang})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/assignments/10/cancel
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/assignments/10/cancel`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/courses
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/courses ()({"title":"John Doe","description":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"category":"John Doe","est_minutes":10,"pass_mark":10,"max_attempts":10,"validity_months":10,"skill_id":10,"skill_level":10,"required_before_work":true,"is_active":true,"tr":{},"items":["John Doe"]})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/items/10/file%3Flang=en
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/items/10/file (lang)(multipart:file)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/rules
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/rules ()({course_id,who,entity_ids:[],location_ids:[{}],department_ids:[{}],designations:[],worker_types:[],due_days,starts_on,repeat,is_active})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/rules
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/rules ()({course_id,who,entity_ids:[{}],location_ids:[],department_ids:[{}],designations:[],worker_types:[],due_days,starts_on,repeat,is_active})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/rules
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/rules ()({course_id,who,entity_ids:[{}],location_ids:[{}],department_ids:[],designations:[],worker_types:[],due_days,starts_on,repeat,is_active})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/rules
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/rules ()({course_id,who,entity_ids:[{}],location_ids:[{}],department_ids:[{}],designations:[],worker_types:[],due_days,starts_on,repeat,is_active})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/sessions
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/sessions ()({course_id,trainer_id,trainer_name,location_id,venue,starts_at,minutes,notes,employee_ids:[]})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/sessions
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/sessions ()({course_id,trainer_id,trainer_name,location_id,venue,starts_at,minutes,notes,employee_ids:[{}]})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/sessions/10/cancel
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/sessions/10/cancel`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/assign
  * Node Name: `http://host.docker.internal:5195/api/learning/assign ()({course_id,employee_ids:[],due_on})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/assign
  * Node Name: `http://host.docker.internal:5195/api/learning/assign ()({course_id,employee_ids:[{}],due_on})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/assign
  * Node Name: `http://host.docker.internal:5195/api/learning/assign ()({course_id,employee_ids:[{}],due_on})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/assignments/10/quiz
  * Node Name: `http://host.docker.internal:5195/api/learning/assignments/10/quiz ()({answers:{John Doe}})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/assignments/10/retry
  * Node Name: `http://host.docker.internal:5195/api/learning/assignments/10/retry`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/assignments/10/seen
  * Node Name: `http://host.docker.internal:5195/api/learning/assignments/10/seen ()({item_id})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/assignments/10/seen
  * Node Name: `http://host.docker.internal:5195/api/learning/assignments/10/seen ()({item_id})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/sessions/10/mark
  * Node Name: `http://host.docker.internal:5195/api/learning/sessions/10/mark ()({marks:[]})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/leaves/comp-off/10/approve
  * Node Name: `http://host.docker.internal:5195/api/leaves/comp-off/10/approve ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/leaves/comp-off/10/reject
  * Node Name: `http://host.docker.internal:5195/api/leaves/comp-off/10/reject ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/leaves/comp-off/claim
  * Node Name: `http://host.docker.internal:5195/api/leaves/comp-off/claim ()({worked_date,reason})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `400`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/leaves/comp-off/claim
  * Node Name: `http://host.docker.internal:5195/api/leaves/comp-off/claim ()({worked_date,reason})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/leaves/request
  * Node Name: `http://host.docker.internal:5195/api/leaves/request ()({employee_id,leave_type,start_date,end_date,reason,half_day,start_time,end_time})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/leaves/year-end
  * Node Name: `http://host.docker.internal:5195/api/leaves/year-end ()({year})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/llm/actions/action_id/decision
  * Node Name: `http://host.docker.internal:5195/api/llm/actions/action_id/decision`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/llm/query
  * Node Name: `http://host.docker.internal:5195/api/llm/query ()({question,history:[{role,content}]})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `400`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/llm/query/stream
  * Node Name: `http://host.docker.internal:5195/api/llm/query/stream ()({question,history:[{role,content}]})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `400`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/llm/traces/trace_id/feedback
  * Node Name: `http://host.docker.internal:5195/api/llm/traces/trace_id/feedback ()({rating,note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/locations
  * Node Name: `http://host.docker.internal:5195/api/locations ()({"latitude":1.2,"longitude":1.2,"radius_m":10,"polygon":[[1.2]],"geofence_mode":"off","geofence_applies_to":"in","name":"ZAP","timezone":"John Doe","is_default":false,"entity_id":10,"state":Oklahoma,"is_factory":false})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/manpower/plans
  * Node Name: `http://host.docker.internal:5195/api/manpower/plans ()({"entity_id":10,"fy_start":10,"start_month":10,"granularity":"month","name":ZAP,"note":"John Doe","lines":[{"department_id":10,"location_id":10,"designation":"John Doe","headcount":[10],"ctc_monthly":0,"note":"John Doe"}]})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/manpower/plans/10/import
  * Node Name: `http://host.docker.internal:5195/api/manpower/plans/10/import ()(multipart:file)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/manpower/plans/10/submit
  * Node Name: `http://host.docker.internal:5195/api/manpower/plans/10/submit ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/manpower/plans/10/submit
  * Node Name: `http://host.docker.internal:5195/api/manpower/plans/10/submit ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/messaging/self-service/test
  * Node Name: `http://host.docker.internal:5195/api/messaging/self-service/test ()({employee_id,text,option_id})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/messaging/self-service/test-file
  * Node Name: `http://host.docker.internal:5195/api/messaging/self-service/test-file ()(multipart:employee_id,text,file)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/messaging/sms-report/secret
  * Node Name: `http://host.docker.internal:5195/api/messaging/sms-report/secret`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/messaging/test
  * Node Name: `http://host.docker.internal:5195/api/messaging/test ()({employee_id,channel})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/messaging/whatsapp/twilio
  * Node Name: `http://host.docker.internal:5195/api/messaging/whatsapp/twilio`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/messaging/whatsapp/webhook
  * Node Name: `http://host.docker.internal:5195/api/messaging/whatsapp/webhook`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/notifications
  * Node Name: `http://host.docker.internal:5195/api/notifications ()({"employee_id":10,"department":"John Doe","location_id":10,"email_copy":false,"title":"John Doe","message":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"category":"announcement","link":"John Doe"})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/notifications/me/10/read
  * Node Name: `http://host.docker.internal:5195/api/notifications/me/10/read`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/oauth/disconnect-all
  * Node Name: `http://host.docker.internal:5195/api/oauth/disconnect-all`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/oauth/requests/rid/allow
  * Node Name: `http://host.docker.internal:5195/api/oauth/requests/rid/allow ()({approve_app})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/oauth/requests/rid/deny
  * Node Name: `http://host.docker.internal:5195/api/oauth/requests/rid/deny`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/offers/10/send
  * Node Name: `http://host.docker.internal:5195/api/offers/10/send`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/offers/10/withdraw
  * Node Name: `http://host.docker.internal:5195/api/offers/10/withdraw ()({reason})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/okrs
  * Node Name: `http://host.docker.internal:5195/api/okrs ()({"title":"John Doe","description":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"level":"John Doe","owner_id":10,"department_id":10,"parent_id":10,"period":"John Doe","start_date":"1970-01-01","end_date":"1970-01-01","status":"John Doe","key_results":[{"title":"John Doe","description":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"category":"John Doe","target_value":1.2,"cu)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/okrs/10/checkins
  * Node Name: `http://host.docker.internal:5195/api/okrs/10/checkins ()({updates:[{goal_id,current_value}],confidence,note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/okrs/10/checkins
  * Node Name: `http://host.docker.internal:5195/api/okrs/10/checkins ()({updates:[{goal_id,current_value}],confidence,note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/okrs/10/key-results
  * Node Name: `http://host.docker.internal:5195/api/okrs/10/key-results ()({"title":"John Doe","description":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"category":"John Doe","target_value":1.2,"current_value":1.2,"unit":"John Doe","weight":1.2,"due_date":"1970-01-01","status":"John Doe"})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/one-on-ones
  * Node Name: `http://host.docker.internal:5195/api/one-on-ones ()({report_id,scheduled_at,duration_minutes,cadence,agenda:[],shared_notes})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/one-on-ones/10/cancel
  * Node Name: `http://host.docker.internal:5195/api/one-on-ones/10/cancel ()({end_series})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/one-on-ones/10/complete
  * Node Name: `http://host.docker.internal:5195/api/one-on-ones/10/complete`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/one-on-ones/10/items
  * Node Name: `http://host.docker.internal:5195/api/one-on-ones/10/items ()({kind,text,owner_id})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/one-on-ones/10/items
  * Node Name: `http://host.docker.internal:5195/api/one-on-ones/10/items ()({kind,text,owner_id})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/org/employees/10/documents
  * Node Name: `http://host.docker.internal:5195/api/org/employees/10/documents ()({kind,number,issuing_country,issue_date,expiry_date,notes})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/org/entities
  * Node Name: `http://host.docker.internal:5195/api/org/entities ()({legal_name,currency,timezone,weekend_days:[{}],registration:{John Doe},address,rules:{},name,country})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/org/entities/10/divisions
  * Node Name: `http://host.docker.internal:5195/api/org/entities/10/divisions ()({name,code})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/overtime
  * Node Name: `http://host.docker.internal:5195/api/overtime ()({employee_id,date,hours,reason})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/overtime
  * Node Name: `http://host.docker.internal:5195/api/overtime ()({employee_id,date,hours,reason})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/overtime/10/approve
  * Node Name: `http://host.docker.internal:5195/api/overtime/10/approve ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/overtime/10/cancel
  * Node Name: `http://host.docker.internal:5195/api/overtime/10/cancel`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/overtime/10/reject
  * Node Name: `http://host.docker.internal:5195/api/overtime/10/reject ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/pay-grades
  * Node Name: `http://host.docker.internal:5195/api/pay-grades ()({"name":ZAP,"entity_id":10,"currency":"John Doe","min_pay":1.2,"mid_pay":1.2,"max_pay":1.2,"is_active":true})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/pay-revisions
  * Node Name: `http://host.docker.internal:5195/api/pay-revisions ()({"name":ZAP,"entity_id":10,"effective_date":"1970-01-01","budget_kind":"John Doe","budget_value":1.2,"filters":{},"exclude_notice":true,"review_cycle_id":10,"matrix":{}})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/pay-revisions/10/step
  * Node Name: `http://host.docker.internal:5195/api/pay-revisions/10/step`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees
  * Node Name: `http://host.docker.internal:5195/api/payees ()({"name":ZAP,"pan":"John Doe","payee_type":"John Doe","category":"John Doe","email":zaproxy@example.com,"phone":9999999999,"gstin":"John Doe","bank_name":"John Doe","bank_account":"John Doe","bank_ifsc":"John Doe","entity_id":10,"is_active":true,"notes":"John Doe"})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/10/certificates
  * Node Name: `http://host.docker.internal:5195/api/payees/10/certificates ()({number,rate,limit,valid_from,valid_to})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/bills
  * Node Name: `http://host.docker.internal:5195/api/payees/bills ()({payee_id,number,bill_date,category,amount,gst,tds_override,override_reason,entity_id,department,location_id,note,check_month})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/bills/10/approve
  * Node Name: `http://host.docker.internal:5195/api/payees/bills/10/approve`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/bills/10/cancel
  * Node Name: `http://host.docker.internal:5195/api/payees/bills/10/cancel ()({reason})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/bills/10/file
  * Node Name: `http://host.docker.internal:5195/api/payees/bills/10/file ()(multipart:file)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/from-agency/10
  * Node Name: `http://host.docker.internal:5195/api/payees/from-agency/10`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/tds-certificates/10/match
  * Node Name: `http://host.docker.internal:5195/api/payees/tds-certificates/10/match ()({payee_id})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/tds-certificates/send
  * Node Name: `http://host.docker.internal:5195/api/payees/tds-certificates/send ()({tax_year,quarter,ids:[]})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/tds-certificates/send
  * Node Name: `http://host.docker.internal:5195/api/payees/tds-certificates/send ()({tax_year,quarter,ids:[{}]})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/tds-certificates/upload%3Ftax_year=10&quarter=10&entity_id=
  * Node Name: `http://host.docker.internal:5195/api/payees/tds-certificates/upload (entity_id,quarter,tax_year)(multipart:file)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/accounts/test%3Fentity_id=
  * Node Name: `http://host.docker.internal:5195/api/payouts/accounts/test (entity_id)({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/batches
  * Node Name: `http://host.docker.internal:5195/api/payouts/batches ()({source,year,month,entity_id,location_id,offcycle_id,released_from,released_to,bill_ids:[],advance_ids:[{}],claim_ids:[{}],trips,mode,note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/batches
  * Node Name: `http://host.docker.internal:5195/api/payouts/batches ()({source,year,month,entity_id,location_id,offcycle_id,released_from,released_to,bill_ids:[{}],advance_ids:[],claim_ids:[{}],trips,mode,note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/batches
  * Node Name: `http://host.docker.internal:5195/api/payouts/batches ()({source,year,month,entity_id,location_id,offcycle_id,released_from,released_to,bill_ids:[{}],advance_ids:[{}],claim_ids:[],trips,mode,note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/batches
  * Node Name: `http://host.docker.internal:5195/api/payouts/batches ()({source,year,month,entity_id,location_id,offcycle_id,released_from,released_to,bill_ids:[{}],advance_ids:[{}],claim_ids:[{}],trips,mode,note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/batches/10/approve
  * Node Name: `http://host.docker.internal:5195/api/payouts/batches/10/approve ()({code,method})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/batches/10/cancel
  * Node Name: `http://host.docker.internal:5195/api/payouts/batches/10/cancel`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/batches/10/paid
  * Node Name: `http://host.docker.internal:5195/api/payouts/batches/10/paid ()({failed:[]})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/batches/10/send-code
  * Node Name: `http://host.docker.internal:5195/api/payouts/batches/10/send-code`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/batches/10/sent
  * Node Name: `http://host.docker.internal:5195/api/payouts/batches/10/sent`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/layouts
  * Node Name: `http://host.docker.internal:5195/api/payouts/layouts ()({"name":ZAP,"columns":["John Doe"],"separator":"John Doe","header_row":true,"total_row":true,"date_format":"John Doe","file_type":"John Doe","codes":{},"note":"John Doe","is_active":true})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/lines/10/cancel
  * Node Name: `http://host.docker.internal:5195/api/payouts/lines/10/cancel`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/lines/10/paid-outside
  * Node Name: `http://host.docker.internal:5195/api/payouts/lines/10/paid-outside ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/lines/10/retry
  * Node Name: `http://host.docker.internal:5195/api/payouts/lines/10/retry`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/razorpayx/webhook
  * Node Name: `http://host.docker.internal:5195/api/payouts/razorpayx/webhook`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `400`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/compute/10/10/10
  * Node Name: `http://host.docker.internal:5195/api/payroll/compute/10/10/10 ()({bonus,deductions})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/finalise
  * Node Name: `http://host.docker.internal:5195/api/payroll/finalise ()({record_ids:[]})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/finalise
  * Node Name: `http://host.docker.internal:5195/api/payroll/finalise ()({record_ids:[{}]})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/holds
  * Node Name: `http://host.docker.internal:5195/api/payroll/holds ()({employee_id,kind,from_month,to_month,reason})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/holds/10/release
  * Node Name: `http://host.docker.internal:5195/api/payroll/holds/10/release ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/inputs/check%3Fyear=10&month=10&entity_id=&location_id=
  * Node Name: `http://host.docker.internal:5195/api/payroll/inputs/check (entity_id,location_id,month,year)(multipart:file)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/inputs/employee/10
  * Node Name: `http://host.docker.internal:5195/api/payroll/inputs/employee/10 ()({year,month,kind,amount,label,note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/inputs/import%3Fyear=10&month=10&entity_id=&location_id=&mode=all_or_nothing
  * Node Name: `http://host.docker.internal:5195/api/payroll/inputs/import (entity_id,location_id,mode,month,year)(multipart:file)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/off-cycle
  * Node Name: `http://host.docker.internal:5195/api/payroll/off-cycle ()({kind,label,pay_date,entity_id,notes})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/off-cycle/10/compute
  * Node Name: `http://host.docker.internal:5195/api/payroll/off-cycle/10/compute`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/off-cycle/10/finalise
  * Node Name: `http://host.docker.internal:5195/api/payroll/off-cycle/10/finalise`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/off-cycle/10/people
  * Node Name: `http://host.docker.internal:5195/api/payroll/off-cycle/10/people ()({people:[{}]})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/off-cycle/10/reopen
  * Node Name: `http://host.docker.internal:5195/api/payroll/off-cycle/10/reopen`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/off-cycle/10/upload
  * Node Name: `http://host.docker.internal:5195/api/payroll/off-cycle/10/upload ()(multipart:file)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/records/10/reopen
  * Node Name: `http://host.docker.internal:5195/api/payroll/records/10/reopen`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/run
  * Node Name: `http://host.docker.internal:5195/api/payroll/run ()({year,month,entity_id,location_id})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/cycles
  * Node Name: `http://host.docker.internal:5195/api/performance/cycles ()({"name":ZAP,"period_start":"1970-01-01","period_end":"1970-01-01","template_id":10,"worker_template_id":10,"entity_ids":[10],"location_ids":[10],"department_ids":[10],"worker_type":"all","joined_before":"1970-01-01","self_review":true,"self_due":"1970-01-01","peer_due":"1970-01-01","manager_due":"1970-01-01","calibration_due":"1970-01-01","release_due":"1970-01-01","guideline":[10]})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/cycles/10/close
  * Node Name: `http://host.docker.internal:5195/api/performance/cycles/10/close`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/cycles/10/launch
  * Node Name: `http://host.docker.internal:5195/api/performance/cycles/10/launch`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/cycles/10/release
  * Node Name: `http://host.docker.internal:5195/api/performance/cycles/10/release ()({include_incomplete})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/forms/10/acknowledge
  * Node Name: `http://host.docker.internal:5195/api/performance/forms/10/acknowledge ()({"comment":Zaproxy dolore alias impedit expedita quisquam.,"disagree":false})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/forms/10/ai-draft
  * Node Name: `http://host.docker.internal:5195/api/performance/forms/10/ai-draft`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/forms/10/calibrate
  * Node Name: `http://host.docker.internal:5195/api/performance/forms/10/calibrate ()({rating,potential,reason})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/forms/10/calibrate
  * Node Name: `http://host.docker.internal:5195/api/performance/forms/10/calibrate ()({rating,potential,reason})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/forms/10/peers
  * Node Name: `http://host.docker.internal:5195/api/performance/forms/10/peers ()({peer_ids:[]})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/forms/10/peers
  * Node Name: `http://host.docker.internal:5195/api/performance/forms/10/peers ()({peer_ids:[{}]})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/peers/10/approve
  * Node Name: `http://host.docker.internal:5195/api/performance/peers/10/approve`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/peers/10/decline
  * Node Name: `http://host.docker.internal:5195/api/performance/peers/10/decline`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/peers/10/reject
  * Node Name: `http://host.docker.internal:5195/api/performance/peers/10/reject ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/peers/10/reject
  * Node Name: `http://host.docker.internal:5195/api/performance/peers/10/reject ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/pips
  * Node Name: `http://host.docker.internal:5195/api/performance/pips ()({employee_id,form_id,reason,goals:[],support,length_days})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/pips
  * Node Name: `http://host.docker.internal:5195/api/performance/pips ()({employee_id,form_id,reason,goals:[],support,length_days})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/pips/10/approve
  * Node Name: `http://host.docker.internal:5195/api/performance/pips/10/approve ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/pips/10/checkins
  * Node Name: `http://host.docker.internal:5195/api/performance/pips/10/checkins ()({note,progress})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/pips/10/checkins
  * Node Name: `http://host.docker.internal:5195/api/performance/pips/10/checkins ()({note,progress})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/pips/10/letter
  * Node Name: `http://host.docker.internal:5195/api/performance/pips/10/letter`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/pips/10/outcome
  * Node Name: `http://host.docker.internal:5195/api/performance/pips/10/outcome ()({outcome,note,extend_days})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/pips/10/outcome
  * Node Name: `http://host.docker.internal:5195/api/performance/pips/10/outcome ()({outcome,note,extend_days})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/pips/10/outcome/approve
  * Node Name: `http://host.docker.internal:5195/api/performance/pips/10/outcome/approve ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/pips/10/outcome/reject
  * Node Name: `http://host.docker.internal:5195/api/performance/pips/10/outcome/reject ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/pips/10/reject
  * Node Name: `http://host.docker.internal:5195/api/performance/pips/10/reject ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/templates
  * Node Name: `http://host.docker.internal:5195/api/performance/templates ()({name,kind,scale_labels:[],competencies:[],questions:[],goals_weight,self_review,peer_feedback,is_active})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/breaches
  * Node Name: `http://host.docker.internal:5195/api/privacy/breaches ()({"found_at":"John Doe","title":"John Doe","description":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"data_affected":["John Doe"],"people_count":10,"people_ids":[10],"severity":"low","kind":"privacy","reported_to_board_at":"John Doe","people_told_at":"John Doe","actions":"John Doe","status":"open"})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/holds
  * Node Name: `http://host.docker.internal:5195/api/privacy/holds ()({employee_id,reason})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/holds/10/release
  * Node Name: `http://host.docker.internal:5195/api/privacy/holds/10/release`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/me/accept
  * Node Name: `http://host.docker.internal:5195/api/privacy/me/accept ()({version,purposes:[]})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `409`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/me/accept
  * Node Name: `http://host.docker.internal:5195/api/privacy/me/accept ()({version,purposes:[]})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/me/withdraw
  * Node Name: `http://host.docker.internal:5195/api/privacy/me/withdraw ()({purpose})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `409`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/me/withdraw
  * Node Name: `http://host.docker.internal:5195/api/privacy/me/withdraw ()({purpose})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/notices
  * Node Name: `http://host.docker.internal:5195/api/privacy/notices ()({title:{},body:{},purposes:[]})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/notices/10/archive
  * Node Name: `http://host.docker.internal:5195/api/privacy/notices/10/archive`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/notices/10/publish
  * Node Name: `http://host.docker.internal:5195/api/privacy/notices/10/publish`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/probation/decisions/10/approve
  * Node Name: `http://host.docker.internal:5195/api/probation/decisions/10/approve ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/probation/decisions/10/reject
  * Node Name: `http://host.docker.internal:5195/api/probation/decisions/10/reject ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/probation/employees/10/start
  * Node Name: `http://host.docker.internal:5195/api/probation/employees/10/start ()({start_date})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/probation/reviews/10/recommend
  * Node Name: `http://host.docker.internal:5195/api/probation/reviews/10/recommend ()({outcome,reason,extend_days})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/probation/reviews/10/recommend
  * Node Name: `http://host.docker.internal:5195/api/probation/reviews/10/recommend ()({outcome,reason,extend_days})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/probation/reviews/10/submit
  * Node Name: `http://host.docker.internal:5195/api/probation/reviews/10/submit ()({"ratings":{"John Doe":"John Doe"},"comment":Zaproxy dolore alias impedit expedita quisquam.,"answers":{}})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/probation/run
  * Node Name: `http://host.docker.internal:5195/api/probation/run`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/profile/requests
  * Node Name: `http://host.docker.internal:5195/api/profile/requests ()(multipart:group,values,note,file)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/profile/requests/10/approve
  * Node Name: `http://host.docker.internal:5195/api/profile/requests/10/approve`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/profile/requests/10/reject
  * Node Name: `http://host.docker.internal:5195/api/profile/requests/10/reject ()({reason,note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/careers/10/apply
  * Node Name: `http://host.docker.internal:5195/api/public/careers/10/apply ()(multipart:name,phone,code,email,vacancy,answers,consent,pool_consent,language,src,expected_pay,resume)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/careers/10/chat
  * Node Name: `http://host.docker.internal:5195/api/public/careers/10/chat ()({"token":"John Doe","message":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"lang":en,"option":"John Doe"})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/careers/10/otp
  * Node Name: `http://host.docker.internal:5195/api/public/careers/10/otp ()({"phone":"9999999999","lang":en,"name":ZAP})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/careers/10/otp/check
  * Node Name: `http://host.docker.internal:5195/api/public/careers/10/otp/check ()({"phone":"9999999999","code":"John Doe","lang":en})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/careers/chat/upload
  * Node Name: `http://host.docker.internal:5195/api/public/careers/chat/upload ()(multipart:token,file,lang)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/careers/link/token/erase
  * Node Name: `http://host.docker.internal:5195/api/public/careers/link/token/erase`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/careers/link/token/keep
  * Node Name: `http://host.docker.internal:5195/api/public/careers/link/token/keep`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/hiring/agency/token
  * Node Name: `http://host.docker.internal:5195/api/public/hiring/agency/token ()(multipart:name,phone,email,note,consent,resume)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/hiring/agency/token
  * Node Name: `http://host.docker.internal:5195/api/public/hiring/agency/token ()(multipart:name,phone,email,note,consent,resume)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/hiring/mail/secret
  * Node Name: `http://host.docker.internal:5195/api/public/hiring/mail/secret`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/interview/book/token%3Flang=en
  * Node Name: `http://host.docker.internal:5195/api/public/interview/book/token (lang)({slot_id})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/interview/book/token%3Flang=en
  * Node Name: `http://host.docker.internal:5195/api/public/interview/book/token (lang)({slot_id})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/interview/book/token/cancel%3Flang=en
  * Node Name: `http://host.docker.internal:5195/api/public/interview/book/token/cancel (lang)({reason})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/interview/book/token/cancel%3Flang=en
  * Node Name: `http://host.docker.internal:5195/api/public/interview/book/token/cancel (lang)({reason})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/join/token/appointment/accept
  * Node Name: `http://host.docker.internal:5195/api/public/join/token/appointment/accept ()({full_name,drawing})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/join/token/appointment/accept
  * Node Name: `http://host.docker.internal:5195/api/public/join/token/appointment/accept ()({full_name,drawing})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/join/token/files
  * Node Name: `http://host.docker.internal:5195/api/public/join/token/files ()(multipart:kind,slot,file)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/join/token/otp
  * Node Name: `http://host.docker.internal:5195/api/public/join/token/otp`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/join/token/submit
  * Node Name: `http://host.docker.internal:5195/api/public/join/token/submit`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/join/token/verify
  * Node Name: `http://host.docker.internal:5195/api/public/join/token/verify ()({code})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/join/token/verify
  * Node Name: `http://host.docker.internal:5195/api/public/join/token/verify ()({code})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/offer/token/accept
  * Node Name: `http://host.docker.internal:5195/api/public/offer/token/accept ()({full_name,drawing})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/offer/token/accept
  * Node Name: `http://host.docker.internal:5195/api/public/offer/token/accept ()({full_name,drawing})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/offer/token/decline
  * Node Name: `http://host.docker.internal:5195/api/public/offer/token/decline ()({reason})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/offer/token/decline
  * Node Name: `http://host.docker.internal:5195/api/public/offer/token/decline ()({reason})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/offer/token/otp
  * Node Name: `http://host.docker.internal:5195/api/public/offer/token/otp`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/offer/token/verify
  * Node Name: `http://host.docker.internal:5195/api/public/offer/token/verify ()({code})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/offer/token/verify
  * Node Name: `http://host.docker.internal:5195/api/public/offer/token/verify ()({code})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/sign/token/decline
  * Node Name: `http://host.docker.internal:5195/api/public/sign/token/decline ()({reason})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/sign/token/decline
  * Node Name: `http://host.docker.internal:5195/api/public/sign/token/decline ()({reason})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/sign/token/otp
  * Node Name: `http://host.docker.internal:5195/api/public/sign/token/otp`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/sign/token/sign
  * Node Name: `http://host.docker.internal:5195/api/public/sign/token/sign ()({full_name,drawing,agree})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/sign/token/sign
  * Node Name: `http://host.docker.internal:5195/api/public/sign/token/sign ()({full_name,drawing,agree})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/sign/token/verify
  * Node Name: `http://host.docker.internal:5195/api/public/sign/token/verify ()({code})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/sign/token/verify
  * Node Name: `http://host.docker.internal:5195/api/public/sign/token/verify ()({code})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/push/subscribe
  * Node Name: `http://host.docker.internal:5195/api/push/subscribe ()({endpoint,keys:{p256dh,auth},sync})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/push/test
  * Node Name: `http://host.docker.internal:5195/api/push/test`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `409`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/push/unsubscribe
  * Node Name: `http://host.docker.internal:5195/api/push/unsubscribe ()({endpoint})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/applicants
  * Node Name: `http://host.docker.internal:5195/api/recruit/applicants ()({"name":"ZAP","phone":9999999999,"email":zaproxy@example.com,"language":en,"city":East Romaineburgh,"experience_years":1.2,"current_employer":"John Doe","current_pay":1.2,"expected_pay":1.2,"notice_days":10,"skills":["John Doe"],"education":["John Doe"],"employers":["John Doe"],"certifications":["John Doe"],"languages":["John Doe"],"tags":["John Doe"],"notes":"John Doe","source":"careers","source_detail":"John Doe","agency_id":10,"referrer_id":10,"pool_consent":true,"consent":false,"entity_id":10,"vacancy_i)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/applicants/10/checked
  * Node Name: `http://host.docker.internal:5195/api/recruit/applicants/10/checked ()({"name":ZAP,"phone":9999999999,"email":zaproxy@example.com,"language":en,"city":East Romaineburgh,"experience_years":1.2,"current_employer":"John Doe","current_pay":1.2,"expected_pay":1.2,"notice_days":10,"skills":["John Doe"],"education":["John Doe"],"employers":["John Doe"],"certifications":["John Doe"],"languages":["John Doe"],"tags":["John Doe"],"notes":"John Doe","source":"careers","source_detail":"John Doe","agency_id":10,"referrer_id":10,"pool_consent":true})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/applicants/10/erase
  * Node Name: `http://host.docker.internal:5195/api/recruit/applicants/10/erase ()({reason})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/applicants/10/files
  * Node Name: `http://host.docker.internal:5195/api/recruit/applicants/10/files ()(multipart:file,kind)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/applicants/10/parse%3Ffile_id=
  * Node Name: `http://host.docker.internal:5195/api/recruit/applicants/10/parse (file_id)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/applications
  * Node Name: `http://host.docker.internal:5195/api/recruit/applications ()({applicant_id,vacancy_id,answers:{},source,expected_pay})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/applications/10/evaluate
  * Node Name: `http://host.docker.internal:5195/api/recruit/applications/10/evaluate`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/applications/10/move
  * Node Name: `http://host.docker.internal:5195/api/recruit/applications/10/move ()({stage,reason,tell})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/applications/10/owner
  * Node Name: `http://host.docker.internal:5195/api/recruit/applications/10/owner ()({owner_id})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/branding/10/logo
  * Node Name: `http://host.docker.internal:5195/api/recruit/branding/10/logo ()(multipart:file)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/accounts/channel/test%3Fentity_id=
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/accounts/channel/test (entity_id)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/mail/poll%3Fentity_id=
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/mail/poll (entity_id)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/mail/upload
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/mail/upload ()(multipart:file,entity_id)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/posts/10/close
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/posts/10/close`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/posts/10/fetch
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/posts/10/fetch`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/referrals
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/referrals ()(multipart:vacancy_id,name,phone,email,note,resume)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/referrals/10/close
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/referrals/10/close`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/vacancies/10/agency-link
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/vacancies/10/agency-link ()({agency_id,fee})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/vacancies/10/post
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/vacancies/10/post ()({channels:[]})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/vacancies/10/sync
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/vacancies/10/sync`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/conversations/10/handback
  * Node Name: `http://host.docker.internal:5195/api/recruit/conversations/10/handback ()({application_id})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/conversations/10/note
  * Node Name: `http://host.docker.internal:5195/api/recruit/conversations/10/note ()({text,application_id})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/conversations/10/send
  * Node Name: `http://host.docker.internal:5195/api/recruit/conversations/10/send ()({text,application_id})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/conversations/10/takeover
  * Node Name: `http://host.docker.internal:5195/api/recruit/conversations/10/takeover ()({application_id})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/conversations/sessions/10/handback
  * Node Name: `http://host.docker.internal:5195/api/recruit/conversations/sessions/10/handback`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/conversations/sessions/10/note
  * Node Name: `http://host.docker.internal:5195/api/recruit/conversations/sessions/10/note ()({text,application_id})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/conversations/sessions/10/send
  * Node Name: `http://host.docker.internal:5195/api/recruit/conversations/sessions/10/send ()({text,application_id})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/conversations/sessions/10/takeover
  * Node Name: `http://host.docker.internal:5195/api/recruit/conversations/sessions/10/takeover`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews ()({application_id,round_no,slot_id,starts_at,minutes,mode,place,interviewer_ids:[],notify})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews ()({application_id,round_no,slot_id,starts_at,minutes,mode,place,interviewer_ids:[{}],notify})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/10/status
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/10/status ()({status,result,reason,notify})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/applications/10/invite
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/applications/10/invite`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/applications/10/reject
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/applications/10/reject ()({reason,tell})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/applications/10/select
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/applications/10/select ()({location_id,joining_date,pay_basis,monthly_salary,pay_rate,salary_structure_id,ctc_annual,shift_id,reporting_manager_id,department,designation,employment_type,rejoin_of_id,internship_track,internship_end,mentor_id,notes,tell})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/drives
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/drives ()({location_id,title,vacancy_ids:[],day,starts,ends,capacity,venue})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/drives
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/drives ()({location_id,title,vacancy_ids:[{}],day,starts,ends,capacity,venue})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/drives/10/checkin
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/drives/10/checkin ()({code})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/drives/10/tokens
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/drives/10/tokens ()({"application_id":10,"applicant_id":10,"vacancy_id":10,"name":ZAP,"phone":9999999999,"language":"en","consent":false,"notify":true})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/slots
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/slots ()({vacancy_id,round_no,day,day_to,from,to,minutes,gap,capacity,interviewer_ids:[],mode,place,skip_off_days})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/slots
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/slots ()({vacancy_id,round_no,day,day_to,from,to,minutes,gap,capacity,interviewer_ids:[{}],mode,place,skip_off_days})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/slots/suggest
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/slots/suggest ()({vacancy_id,round_no,day,day_to,minutes,interviewer_ids:[],create,pick:[],capacity,mode,place})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/slots/suggest
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/slots/suggest ()({vacancy_id,round_no,day,day_to,minutes,interviewer_ids:[{}],create,pick:[],capacity,mode,place})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/pool/invite
  * Node Name: `http://host.docker.internal:5195/api/recruit/pool/invite ()({vacancy_id,applicant_ids:[]})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/pool/invite
  * Node Name: `http://host.docker.internal:5195/api/recruit/pool/invite ()({vacancy_id,applicant_ids:[{}]})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/pool/search
  * Node Name: `http://host.docker.internal:5195/api/recruit/pool/search ()({vacancy_id,q,location,min_experience,skills:[],consent_only,limit})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/requisitions
  * Node Name: `http://host.docker.internal:5195/api/recruit/requisitions ()({location_id,department_id,designation,headcount,grade_id,employment_type,budget_monthly,reason,replacing_id,justification,needed_by,template_id,approver_id})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/requisitions/10/submit
  * Node Name: `http://host.docker.internal:5195/api/recruit/requisitions/10/submit ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/requisitions/10/vacancy
  * Node Name: `http://host.docker.internal:5195/api/recruit/requisitions/10/vacancy ()({title,hiring_manager_id,recruiter_id,closes_on,pay_disclosure})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/requisitions/plan-check
  * Node Name: `http://host.docker.internal:5195/api/recruit/requisitions/plan-check ()({location_id,department_id,designation,headcount,reason,needed_by})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/templates
  * Node Name: `http://host.docker.internal:5195/api/recruit/templates ()({"name":ZAP,"designation":"John Doe","description":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"i18n":{},"questions":["John Doe"],"skills":["John Doe"],"rounds":["John Doe"],"experience_min":1.2,"education":"John Doe","grade_id":10,"entity_id":10,"is_active":true})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/templates/10/archive
  * Node Name: `http://host.docker.internal:5195/api/recruit/templates/10/archive`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/vacancies
  * Node Name: `http://host.docker.internal:5195/api/recruit/vacancies ()({"requisition_id":10,"template_id":10,"location_id":10,"department_id":10,"designation":"John Doe","title":"John Doe","description":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"i18n":{},"openings":10,"employment_type":"John Doe","shift_id":10,"grade_id":10,"pay_basis":"monthly","pay_min":1.2,"pay_target":1.2,"pay_max":1.2,"pay_disclosure":"none","notice_max_days":10,"experience_min":1.2,"education":"John Doe","questions":["John Doe"],"ski)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/vacancies/10/draft
  * Node Name: `http://host.docker.internal:5195/api/recruit/vacancies/10/draft`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/vacancies/10/status
  * Node Name: `http://host.docker.internal:5195/api/recruit/vacancies/10/status ()({status})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/builtin/key/preview
  * Node Name: `http://host.docker.internal:5195/api/report-builder/builtin/key/preview ()({params:{John Doe}})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/builtin/key/run
  * Node Name: `http://host.docker.internal:5195/api/report-builder/builtin/key/run ()({params:{John Doe},format})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/builtin/key/run
  * Node Name: `http://host.docker.internal:5195/api/report-builder/builtin/key/run ()({params:{John Doe},format})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/favourites/key
  * Node Name: `http://host.docker.internal:5195/api/report-builder/favourites/key`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/favourites/key/
  * Node Name: `http://host.docker.internal:5195/api/report-builder/favourites/key/`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/preview
  * Node Name: `http://host.docker.internal:5195/api/report-builder/preview ()({"definition":{},"report_id":10,"name":ZAP})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/reports
  * Node Name: `http://host.docker.internal:5195/api/report-builder/reports ()({"name":"ZAP","description":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"definition":{"John Doe":"John Doe"},"template_key":"John Doe"})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/reports/10/pin
  * Node Name: `http://host.docker.internal:5195/api/report-builder/reports/10/pin`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/run
  * Node Name: `http://host.docker.internal:5195/api/report-builder/run ()({"definition":{},"report_id":10,"name":ZAP,"format":"xlsx"})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/reports/schedules
  * Node Name: `http://host.docker.internal:5195/api/reports/schedules ()({send_time,recipients:[],scope,scope_id,scope_value,name,frequency})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/reports/schedules/10/run
  * Node Name: `http://host.docker.internal:5195/api/reports/schedules/10/run`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/reviews/generate
  * Node Name: `http://host.docker.internal:5195/api/reviews/generate ()({employee_id,review_period,year,tone})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/reviews/generate
  * Node Name: `http://host.docker.internal:5195/api/reviews/generate ()({employee_id,review_period,year,tone})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/salary/calculator
  * Node Name: `http://host.docker.internal:5195/api/salary/calculator ()({"structure_id":10,"components":["John Doe"],"ctc_annual":1.2,"gross":1.2,"entity_id":10,"state":Oklahoma,"regime":"John Doe","overrides":{}})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/salary/employees/10/ctc
  * Node Name: `http://host.docker.internal:5195/api/salary/employees/10/ctc ()({ctc_annual,effective_date,reason})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/salary/structures
  * Node Name: `http://host.docker.internal:5195/api/salary/structures ()({"name":ZAP,"entity_id":10,"description":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"components":["John Doe"],"is_active":true})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/scim/v2/Users
  * Node Name: `http://host.docker.internal:5195/api/scim/v2/Users`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/attest/key
  * Node Name: `http://host.docker.internal:5195/api/security-controls/attest/key ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/attest/key
  * Node Name: `http://host.docker.internal:5195/api/security-controls/attest/key ()({note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/risks/import
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/risks/import ()(multipart:file)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("#set($engine=\"\")\n#set($proc=$engine.getClass().forName(\"java.lang.Runtime\").getRuntime().exec(\"sleep 15\"))\n#set($null=$proc.waitFor())\n${null}")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("#{%x(sleep 15)}")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("#{global.process.mainModule.require('child_process').execSync('sleep 15').toString()}")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("${@print(chr(122).chr(97).chr(112).chr(95).chr(116).chr(111).chr(107).chr(101).chr(110))}")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("${@print(chr(122).chr(97).chr(112).chr(95).chr(116).chr(111).chr(107).chr(101).chr(110))}\\")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("${__import__(\"subprocess\").check_output(\"sleep 15\", shell=True)}")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("'")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("'(")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("';print(chr(122).chr(97).chr(112).chr(95).chr(116).chr(111).chr(107).chr(101).chr(110));$var='")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("+response.write({0}*{1})+")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("2330932183231712238.owasp.org")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("5;URL='https://2330932183231712238.owasp.org'")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("5;URL='https://2330932183231712238.owasp.org/?John Doe'")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()(";")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()(";print(chr(122).chr(97).chr(112).chr(95).chr(116).chr(111).chr(107).chr(101).chr(110));")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("<!--")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("<!--#EXEC cmd=\"dir \\\"-->")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("<!--#EXEC cmd=\"ls /\"-->")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("<")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("<#assign ex=\"freemarker.template.utility.Execute\"?new()> ${ ex(\"sleep 15\") }")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("<%= global.process.mainModule.require('child_process').execSync('sleep 15').toString()%>")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("<%=%x(sleep 15)%>")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("<xsl:value-of select=\"document('http://host.docker.internal:22')\"/>")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("<xsl:value-of select=\"php:function('exec','erroneous_command 2>&amp;1')\"/>")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("<xsl:value-of select=\"system-property('xsl:vendor')\"/>")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("<xsl:value-of select=\"system-property('xsl:vendor')\"/><!--")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("<xsl:variable name=\"rtobject\" select=\"runtime:getRuntime()\"/>\n<xsl:variable name=\"process\" select=\"runtime:exec($rtobject,'erroneous_command')\"/>\n<xsl:variable name=\"waiting\" select=\"process:waitFor($process)\"/>\n<xsl:value-of select=\"$process\"/>")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("DnCEhxugeVREKwSRoVcrZcDvGrQrcdpGxQaktIZfnXFJnrjaeqYgBJKsmQfbEqardTDDXLILYMiXcaNQdNNXViyxEZNkOLiCUdfcoQePEThDwOvWSiXcAONmVjaDAxvcJcVhHNHpbruqrtitGZXjxEIJaEEtZkbPCuNuibSYQoVFoEFWqQZtydFiLncmUbmNsTHliiiixjuyTDLZMIHmLUbylawmUciXpQFEeKgSGJnmOmIWqjUsQLlAGEKslATEqWEwwnDymhCcfVmNuNHeFtdCQXtAAgDhUiRcTVWYjwtWBDXtEiobStqhHrYqKgBtIEEyomqJACBsxXjEsFFXJxgSUsCykMAVVfJPUKBbFYncJSBLlFqrEhRwjVDFrigCEabjrHmOkDqXYDMnkydDYmTJLFdWNMVpxlpsmlVViQBDGZbGJhTXYlwcLndixfdSxRlgQmVcVAskBTtYsUfkcHgwutYZnSIMeJcsesGeNtUvnmKpYAnTbQtcTXdJUkd)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("John Doe AND 1=1 -- ")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("John Doe AND 1=1")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("John Doe UNION ALL select NULL -- ")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("John Doe")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("John Doe' AND '1'='1")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("John Doe' AND '1'='1' -- ")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("John Doe' UNION ALL select NULL -- ")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("John Doe'")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("John Doe'(")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("John Doe') UNION ALL select NULL -- ")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("John Doe) UNION ALL select NULL -- ")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("John Doe;")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("John Doe\" AND \"1\"=\"1")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("John Doe\" AND \"1\"=\"1\" -- ")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("John Doe\" UNION ALL select NULL -- ")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("John Doe\"")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("Set-cookie: Tamper=88461cd4-f968-4f55-a651-ebdd82bf03e1")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("URL='http://2330932183231712238.owasp.org'")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("ZAP %1!s%2!s%3!s%4!s%5!s%6!s%7!s%8!s%9!s%10!s%11!s%12!s%13!s%14!s%15!s%16!s%17!s%18!s%19!s%20!s%21!n%22!n%23!n%24!n%25!n%26!n%27!n%28!n%29!n%30!n%31!n%32!n%33!n%34!n%35!n%36!n%37!n%38!n%39!n%40!n\n")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("ZAP")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("ZAP%n%s%n%s%n%s%n%s%n%s%n%s%n%s%n%s%n%s%n%s%n%s%n%s%n%s%n%s%n%s%n%s%n%s%n%s%n%s%n%s\n")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("\"")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("\"'")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("\"+response.write(938,619*618,084)+\"")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("\"/><xsl:value-of select=\"system-property('xsl:vendor')\"/><!--")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("\";print(chr(122).chr(97).chr(112).chr(95).chr(116).chr(111).chr(107).chr(101).chr(110));$var=\"")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("\"><!--#EXEC cmd=\"dir \\\"--><")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("\"><!--#EXEC cmd=\"ls /\"--><")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("]]>")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("any?\nSet-cookie: Tamper=88461cd4-f968-4f55-a651-ebdd82bf03e1")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("any?\r\nSet-cookie: Tamper=88461cd4-f968-4f55-a651-ebdd82bf03e1")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("any?\r\nSet-cookie: Tamper=88461cd4-f968-4f55-a651-ebdd82bf03e1\r\n")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("any\nSet-cookie: Tamper=88461cd4-f968-4f55-a651-ebdd82bf03e1")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("any\r\nSet-cookie: Tamper=88461cd4-f968-4f55-a651-ebdd82bf03e1")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("any\r\nSet-cookie: Tamper=88461cd4-f968-4f55-a651-ebdd82bf03e1\r\n")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("http://\\2330932183231712238.owasp.org")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("http://www.google.com")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("http://www.google.com/")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("http://www.google.com/search?q=ZAP")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("http://www.google.com:80/")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("http://www.google.com:80/search?q=ZAP")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("https://2330932183231712238%2eowasp%2eorg")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("https://2330932183231712238.owasp.org")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("https://2330932183231712238.owasp.org/?John Doe")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("https://\\2330932183231712238.owasp.org")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("response.write(938,619*618,084)")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("system-property('xsl:vendor')/>")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("www.google.com")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("www.google.com/")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("www.google.com/search?q=ZAP")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("www.google.com:80/")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("www.google.com:80/search?q=ZAP")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("zj 6833*7507 zj")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("zj#set($x=2269*4763)${x}zj")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("zj#{3833*3882}zj")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("zj${7305*3783}zj")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("zj<%=5435*3444%>zj")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("zj<p th:text=\"${8530*6079}\"></p>zj")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("zj{#3384*5887}zj")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("zj{9844*6974}zj")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("zj{@6949*1587}zj")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("zj{@math key=\"7847\" method=\"multiply\" operand=\"2031\"/}zj")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("zj{{5607*1423}}zj")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("zj{{75470|add:79350}}zj")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("zj{{=4747*8692}}zj")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("zj{{print \"1546\" \"3278\"}}zj")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("{system(\"sleep 15\")}")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("{{= global.process.mainModule.require('child_process').execSync('sleep 15').toString() }}")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("{{\"\".__class__.__mro__[1].__subclasses__()[157].__repr__.__globals__.get(\"__builtins__\").get(\"__import__\")(\"subprocess\").check_output(\"sleep 15\")}}")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("{{__import__(\"subprocess\").check_output(\"sleep 15\", shell=True)}}")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors ()("{{range.constructor(\"return eval(\\\"global.process.mainModule.require('child_process').execSync('sleep 15').toString()\\\")\")()}}")`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10/file
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10/file ()(multipart:file)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/snapshot
  * Node Name: `http://host.docker.internal:5195/api/security-controls/snapshot`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/starter-pack
  * Node Name: `http://host.docker.internal:5195/api/security-controls/starter-pack`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/employees/10/reset-mfa
  * Node Name: `http://host.docker.internal:5195/api/security/employees/10/reset-mfa`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/employees/10/sign-out-everywhere
  * Node Name: `http://host.docker.internal:5195/api/security/employees/10/sign-out-everywhere`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/employees/10/unlock
  * Node Name: `http://host.docker.internal:5195/api/security/employees/10/unlock`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/mfa/code/enable
  * Node Name: `http://host.docker.internal:5195/api/security/mfa/code/enable`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `409`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/mfa/default
  * Node Name: `http://host.docker.internal:5195/api/security/mfa/default ()({method})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/mfa/disable
  * Node Name: `http://host.docker.internal:5195/api/security/mfa/disable ()({"password":ZAP,"code":"John Doe"})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/mfa/method/disable
  * Node Name: `http://host.docker.internal:5195/api/security/mfa/method/disable ()({"password":ZAP,"code":"John Doe"})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/mfa/recovery-codes
  * Node Name: `http://host.docker.internal:5195/api/security/mfa/recovery-codes ()({"password":ZAP,"code":"John Doe"})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/mfa/setup/confirm
  * Node Name: `http://host.docker.internal:5195/api/security/mfa/setup/confirm ()({code})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/verify/confirm
  * Node Name: `http://host.docker.internal:5195/api/security/verify/confirm ()({channel,code})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/verify/send
  * Node Name: `http://host.docker.internal:5195/api/security/verify/send ()({channel})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shifts
  * Node Name: `http://host.docker.internal:5195/api/shifts ()({name,start_time,end_time,grace_minutes,lunch_start,lunch_end,checkout_from,half_day_minutes,overtime_after_minutes,overtime_multiplier,holiday_ot_multiplier,auto_break_minutes,ot_min_minutes,ot_round_minutes,weekly_offs:[],entity_id,is_default})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shifts
  * Node Name: `http://host.docker.internal:5195/api/shifts ()({name,start_time,end_time,grace_minutes,lunch_start,lunch_end,checkout_from,half_day_minutes,overtime_after_minutes,overtime_multiplier,holiday_ot_multiplier,auto_break_minutes,ot_min_minutes,ot_round_minutes,weekly_offs:[{}],entity_id,is_default})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shifts/assign
  * Node Name: `http://host.docker.internal:5195/api/shifts/assign ()({employee_ids:[],shift_id,start_date,end_date})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shifts/assign
  * Node Name: `http://host.docker.internal:5195/api/shifts/assign ()({employee_ids:[{}],shift_id,start_date,end_date})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/incidents
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/incidents ()({location_id,line_id,occurred_at,kind,description,actions,people:[],days_lost})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/incidents
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/incidents ()({location_id,line_id,occurred_at,kind,description,actions,people:[{}],days_lost})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/lines
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/lines ()({name,location_id,headcount,requirements:[{skill_id,min_level,count}]})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/piece-rates
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/piece-rates ()({code,name,unit,rate,target_per_day,incentive_rate})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/ppe
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/ppe ()({employee_id,item,size,quantity,issued_on,replace_by,notes})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/skills
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/skills ()({name,category,needs_certificate})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/sso/admin/providers
  * Node Name: `http://host.docker.internal:5195/api/sso/admin/providers ()({name,kind,issuer,client_id,client_secret,clear_secret,scopes,allowed_domains:[],password_off,is_active})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/sso/admin/providers/10/test
  * Node Name: `http://host.docker.internal:5195/api/sso/admin/providers/10/test`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/sso/callback
  * Node Name: `http://host.docker.internal:5195/api/sso/callback ()({"code":"John Doe","state":Oklahoma,"error":"John Doe","error_description":"John Doe"})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/surveys/10/answer
  * Node Name: `http://host.docker.internal:5195/api/surveys/10/answer ()({answers:{John Doe}})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/surveys/admin
  * Node Name: `http://host.docker.internal:5195/api/surveys/admin ()({title,template,kind,intro,anonymous,whatsapp,entity_ids:[],location_ids:[{}],department_ids:[{}],worker_type,opens_on,closes_on,repeat,questions:[]})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/surveys/admin
  * Node Name: `http://host.docker.internal:5195/api/surveys/admin ()({title,template,kind,intro,anonymous,whatsapp,entity_ids:[{}],location_ids:[],department_ids:[{}],worker_type,opens_on,closes_on,repeat,questions:[]})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/surveys/admin
  * Node Name: `http://host.docker.internal:5195/api/surveys/admin ()({title,template,kind,intro,anonymous,whatsapp,entity_ids:[{}],location_ids:[{}],department_ids:[],worker_type,opens_on,closes_on,repeat,questions:[]})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/surveys/admin
  * Node Name: `http://host.docker.internal:5195/api/surveys/admin ()({title,template,kind,intro,anonymous,whatsapp,entity_ids:[{}],location_ids:[{}],department_ids:[{}],worker_type,opens_on,closes_on,repeat,questions:[]})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/surveys/admin/10/ai-summary
  * Node Name: `http://host.docker.internal:5195/api/surveys/admin/10/ai-summary`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/surveys/admin/10/close
  * Node Name: `http://host.docker.internal:5195/api/surveys/admin/10/close ()({stop_repeat})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/surveys/admin/10/open
  * Node Name: `http://host.docker.internal:5195/api/surveys/admin/10/open`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/surveys/admin/10/share
  * Node Name: `http://host.docker.internal:5195/api/surveys/admin/10/share ()({text})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/surveys/admin/audience
  * Node Name: `http://host.docker.internal:5195/api/surveys/admin/audience ()({entity_ids:[],location_ids:[{}],department_ids:[{}],worker_type})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/surveys/admin/audience
  * Node Name: `http://host.docker.internal:5195/api/surveys/admin/audience ()({entity_ids:[{}],location_ids:[],department_ids:[{}],worker_type})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/surveys/admin/audience
  * Node Name: `http://host.docker.internal:5195/api/surveys/admin/audience ()({entity_ids:[{}],location_ids:[{}],department_ids:[],worker_type})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/surveys/admin/audience
  * Node Name: `http://host.docker.internal:5195/api/surveys/admin/audience ()({entity_ids:[{}],location_ids:[{}],department_ids:[{}],worker_type})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/admins
  * Node Name: `http://host.docker.internal:5195/api/system/admins ()({name,email,hr_role,company_ids:[],group,language,join_date})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/admins
  * Node Name: `http://host.docker.internal:5195/api/system/admins ()({name,email,hr_role,company_ids:[{}],group,language,join_date})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/admins/10/deactivate
  * Node Name: `http://host.docker.internal:5195/api/system/admins/10/deactivate`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/admins/10/email
  * Node Name: `http://host.docker.internal:5195/api/system/admins/10/email ()({email})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/admins/10/reactivate
  * Node Name: `http://host.docker.internal:5195/api/system/admins/10/reactivate`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/admins/10/resend
  * Node Name: `http://host.docker.internal:5195/api/system/admins/10/resend`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/admins/10/reset-2step
  * Node Name: `http://host.docker.internal:5195/api/system/admins/10/reset-2step`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/auth/login
  * Node Name: `http://host.docker.internal:5195/api/system/auth/login ()({email,password})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/auth/login
  * Node Name: `http://host.docker.internal:5195/api/system/auth/login ()({email,password})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/auth/logout
  * Node Name: `http://host.docker.internal:5195/api/system/auth/logout`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/auth/method
  * Node Name: `http://host.docker.internal:5195/api/system/auth/method ()({challenge_token,method})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/auth/method
  * Node Name: `http://host.docker.internal:5195/api/system/auth/method ()({challenge_token,method})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/auth/refresh
  * Node Name: `http://host.docker.internal:5195/api/system/auth/refresh`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/auth/verify
  * Node Name: `http://host.docker.internal:5195/api/system/auth/verify ()({challenge_token,code})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/auth/verify
  * Node Name: `http://host.docker.internal:5195/api/system/auth/verify ()({challenge_token,code})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/companies
  * Node Name: `http://host.docker.internal:5195/api/system/companies ()({legal_name,currency,timezone,weekend_days:[{}],registration:{John Doe},address,rules:{},name,country})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/factories
  * Node Name: `http://host.docker.internal:5195/api/system/factories ()({"company_id":10,"name":"ZAP","timezone":"John Doe","state":Oklahoma})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/me/app/confirm
  * Node Name: `http://host.docker.internal:5195/api/system/me/app/confirm ()({setup_token,code})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/me/app/disable
  * Node Name: `http://host.docker.internal:5195/api/system/me/app/disable ()({password})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/me/app/start
  * Node Name: `http://host.docker.internal:5195/api/system/me/app/start`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/roots
  * Node Name: `http://host.docker.internal:5195/api/system/roots ()({name,email})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/roots/10/deactivate
  * Node Name: `http://host.docker.internal:5195/api/system/roots/10/deactivate`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/roots/10/reactivate
  * Node Name: `http://host.docker.internal:5195/api/system/roots/10/reactivate`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/roots/10/resend
  * Node Name: `http://host.docker.internal:5195/api/system/roots/10/resend`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tasks
  * Node Name: `http://host.docker.internal:5195/api/tasks ()({"employee_id":10,"title":"John Doe","description":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"priority":"medium","due_date":"1970-01-01"})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/certificates/10/match
  * Node Name: `http://host.docker.internal:5195/api/tax/certificates/10/match ()({employee_id})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/certificates/10/unpublish
  * Node Name: `http://host.docker.internal:5195/api/tax/certificates/10/unpublish ()({reason})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/certificates/publish
  * Node Name: `http://host.docker.internal:5195/api/tax/certificates/publish ()({tax_year,ids:[]})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/certificates/publish
  * Node Name: `http://host.docker.internal:5195/api/tax/certificates/publish ()({tax_year,ids:[{}]})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/certificates/upload%3Ftax_year=10&entity_id=
  * Node Name: `http://host.docker.internal:5195/api/tax/certificates/upload (entity_id,tax_year)(multipart:file)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/declarations/10/unlock
  * Node Name: `http://host.docker.internal:5195/api/tax/declarations/10/unlock`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/me/proofs%3Ffy=
  * Node Name: `http://host.docker.internal:5195/api/tax/me/proofs (fy)(multipart:item,amount,file)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/me/submit%3Ffy=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/tax/me/submit (fy)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/proofs/10/review
  * Node Name: `http://host.docker.internal:5195/api/tax/proofs/10/review ()({status,accepted_amount,note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/timeguard/review
  * Node Name: `http://host.docker.internal:5195/api/timeguard/review ()({key,employee_id,status,note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/timeguard/summary
  * Node Name: `http://host.docker.internal:5195/api/timeguard/summary ()({start,end})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/timeguard/summary/stream
  * Node Name: `http://host.docker.internal:5195/api/timeguard/summary/stream ()({start,end})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/timesheets/reopen
  * Node Name: `http://host.docker.internal:5195/api/timesheets/reopen ()({year,month,employee_ids:[],reason})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/timesheets/reopen
  * Node Name: `http://host.docker.internal:5195/api/timesheets/reopen ()({year,month,employee_ids:[{}],reason})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/timesheets/sign
  * Node Name: `http://host.docker.internal:5195/api/timesheets/sign ()({year,month,employee_ids:[],note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/timesheets/sign
  * Node Name: `http://host.docker.internal:5195/api/timesheets/sign ()({year,month,employee_ids:[{}],note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/v1/leaves
  * Node Name: `http://host.docker.internal:5195/api/v1/leaves ()({employee_code,leave_type,start_date,end_date,reason,half_day})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/v1/punches
  * Node Name: `http://host.docker.internal:5195/api/v1/punches ()({employee_code,time,direction,device,client_uuid})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/vault/documents/10/file
  * Node Name: `http://host.docker.internal:5195/api/vault/documents/10/file ()(multipart:file)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/vault/documents/10/reject
  * Node Name: `http://host.docker.internal:5195/api/vault/documents/10/reject ()({reason,note})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/vault/documents/10/verify
  * Node Name: `http://host.docker.internal:5195/api/vault/documents/10/verify`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/vault/me/documents
  * Node Name: `http://host.docker.internal:5195/api/vault/me/documents ()(multipart:kind,number,issuing_country,issue_date,expiry_date,notes,file)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/vault/policies/10/ack
  * Node Name: `http://host.docker.internal:5195/api/vault/policies/10/ack`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `409`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/vault/policies/10/file
  * Node Name: `http://host.docker.internal:5195/api/vault/policies/10/file ()(multipart:file)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/vault/policies/10/publish
  * Node Name: `http://host.docker.internal:5195/api/vault/policies/10/publish ()({require_ack,audience:{}})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/vault/policies/10/remind
  * Node Name: `http://host.docker.internal:5195/api/vault/policies/10/remind`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/workflow/automations
  * Node Name: `http://host.docker.internal:5195/api/workflow/automations ()({"name":"ZAP","event":"John Doe","conditions":[{"field":"John Doe","op":"eq","value":"John Doe"}],"actions":[{"type":"notify","journey_kind":"onboarding","template_id":10,"to":"hr","title":"John Doe","message":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"due_in_days":10,"priority":"low","link":"John Doe"}],"is_active":true})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/workflow/delegations
  * Node Name: `http://host.docker.internal:5195/api/workflow/delegations ()({delegate_id,start_date,end_date,note,delegator_id})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/workflow/sla/run
  * Node Name: `http://host.docker.internal:5195/api/workflow/sla/run`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/iclock/cdata%3FSN=&table=&Stamp=
  * Node Name: `http://host.docker.internal:5195/iclock/cdata (SN,Stamp,table)`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `400`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/advances/settings%3Fentity_id=
  * Node Name: `http://host.docker.internal:5195/api/advances/settings (entity_id)({enabled,share,cap,minimum,per_month,open_from,open_to,interns})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agencies/10
  * Node Name: `http://host.docker.internal:5195/api/agencies/10 ()({"contact_person":"John Doe","email":zaproxy@example.com,"phone":9999999999,"gstin":"John Doe","default_shift_id":10,"notes":"John Doe","licence_no":"John Doe","licence_expiry":"1970-01-01","service_charge_pct":1.2,"name":ZAP,"is_active":true})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/10
  * Node Name: `http://host.docker.internal:5195/api/agreements/10 ()({"title":"John Doe","kind":"nda","template_id":10,"starter":"John Doe","html":"John Doe","entity_id":10,"fields":{"John Doe":"John Doe"},"signers":[{"party":"outside","role":"signer","employee_id":10,"candidate_id":10,"payee_id":10,"name":ZAP,"phone":9999999999,"email":zaproxy@example.com,"language":en,"boxes":["John Doe"]}],"order":"sequential","expires_in_days":10,"message":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"signer_download":t)`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/templates/10
  * Node Name: `http://host.docker.internal:5195/api/agreements/templates/10 ()({"name":ZAP,"kind":"nda","html":"John Doe","entity_id":10,"starter":"John Doe","is_active":true})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/ai/settings
  * Node Name: `http://host.docker.internal:5195/api/ai/settings ()({"url":https://zap.example.com,"api_key":"John Doe","model":"John Doe","ocr_model":"John Doe"})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/assets/10
  * Node Name: `http://host.docker.internal:5195/api/assets/10 ()({"category_id":10,"tag":"John Doe","name":ZAP,"serial":"John Doe","location_id":10,"purchase_date":"John Doe","cost":1.2,"supplier":"John Doe","invoice_no":"John Doe","warranty_end":"John Doe","amc_end":"John Doe","condition":"John Doe","notes":"John Doe"})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/assets/10/exit-charge
  * Node Name: `http://host.docker.internal:5195/api/assets/10/exit-charge ()({amount,note})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/assets/categories/10
  * Node Name: `http://host.docker.internal:5195/api/assets/categories/10 ()({"name":ZAP,"prefix":"John Doe","life_years":1.2,"owners":[10],"is_active":true})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/attendance/day
  * Node Name: `http://host.docker.internal:5195/api/attendance/day ()({employee_id,date,login_time,lunch_time,logout_time})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benchmarks/maps
  * Node Name: `http://host.docker.internal:5195/api/benchmarks/maps ()([{job_key,designation,designations:[],grade_id}..])`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benchmarks/regions
  * Node Name: `http://host.docker.internal:5195/api/benchmarks/regions ()([{region,location_ids:[]},{region,location_ids:[{}]}])`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benchmarks/regions
  * Node Name: `http://host.docker.internal:5195/api/benchmarks/regions ()([{region,location_ids:[{}]},{region,location_ids:[]}])`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benchmarks/regions
  * Node Name: `http://host.docker.internal:5195/api/benchmarks/regions ()([{region,location_ids:[{}]}..])`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benchmarks/settings
  * Node Name: `http://host.docker.internal:5195/api/benchmarks/settings ()({ageing_pct,min_group,revision_market_guideline})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/me/dependants/10
  * Node Name: `http://host.docker.internal:5195/api/benefits/me/dependants/10 ()({"name":ZAP,"relation":"John Doe","date_of_birth":"1970-01-01","gender":"John Doe","document_id":10,"is_active":true})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/members/10
  * Node Name: `http://host.docker.internal:5195/api/benefits/members/10 ()({member_id})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/plans/10
  * Node Name: `http://host.docker.internal:5195/api/benefits/plans/10 ()({"kind":"John Doe","name":ZAP,"insurer":"John Doe","policy_no":"John Doe","tpa_name":"John Doe","tpa_helpline":"John Doe","claim_url":"John Doe","valid_from":"1970-01-01","valid_to":"1970-01-01","window_from":"1970-01-01","window_to":"1970-01-01","cover_type":"John Doe","sum_insured":1.2,"ctc_multiple":1.2,"mandatory":true,"eligibility":{},"dependants":{},"premium":{},"top_ups":["John Doe"],"recovery":"John Doe","refund_on_exit":true,"join_days":10,"life_event_days":10,"entity_id":10,"file_layout":["John Do)`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/candidates/10
  * Node Name: `http://host.docker.internal:5195/api/candidates/10 ()({"name":ZAP,"phone":9999999999,"email":zaproxy@example.com,"location_id":10,"department":"John Doe","designation":"John Doe","reporting_manager_id":10,"shift_id":10,"line_id":10,"employment_type":"full_time","pay_basis":"monthly","monthly_salary":1.2,"pay_rate":1.2,"salary_structure_id":10,"ctc_annual":1.2,"joining_date":"1970-01-01","source":"walk_in","referred_by_id":10,"agency_id":10,"rejoin_of_id":10,"language":en,"notes":"John Doe","internship_track":"intern","internship_end":"1970-01-01","mentor_id":1)`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/candidates/10/bgv
  * Node Name: `http://host.docker.internal:5195/api/candidates/10/bgv ()({status,note,override})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/dues/settings
  * Node Name: `http://host.docker.internal:5195/api/compliance/dues/settings ()({tds_interest_month,tds_234e_day,pf_interest_year,pf_damages_year,esi_interest_year})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/employees/10/statutory
  * Node Name: `http://host.docker.internal:5195/api/compliance/employees/10/statutory ()({uan,pf_number,esic_ip,pan,bank_name,bank_account,bank_ifsc,payment_mode,wps_person_id,iban,bank_routing_code})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/minimum-wages/10
  * Node Name: `http://host.docker.internal:5195/api/compliance/minimum-wages/10 ()({monthly,daily,effective_from,notes})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/rates/10
  * Node Name: `http://host.docker.internal:5195/api/compliance/rates/10 ()({effective_from,data:{},notes,source_url})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/tds-deductor
  * Node Name: `http://host.docker.internal:5195/api/compliance/tds-deductor ()({"entity_id":10,"address1":688 Zaproxy Ridge,"address2":Suite 473,"address3":"John Doe","address4":"John Doe","address5":"John Doe","state":Oklahoma,"pin":"John Doe","email":zaproxy@example.com,"phone":9999999999,"deductor_type":"John Doe","person_name":"John Doe","person_designation":"John Doe","person_pan":"John Doe","person_address1":"John Doe","person_state":"John Doe","person_pin":"John Doe","person_email":"John Doe","person_phone":"John Doe","gstin":"John Doe"})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/custom-fields/10
  * Node Name: `http://host.docker.internal:5195/api/custom-fields/10 ()({label,options:[],required,help,show_in_list,employee_editable,sort,is_active})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/departments/10
  * Node Name: `http://host.docker.internal:5195/api/departments/10 ()({"name":ZAP,"code":"John Doe","description":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"head_id":10,"parent_id":10,"is_active":true})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/biometric/10
  * Node Name: `http://host.docker.internal:5195/api/devices/biometric/10 ()({"name":ZAP,"kind":"zkteco","location_id":10,"direction":"entry","is_active":true})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/cameras/10
  * Node Name: `http://host.docker.internal:5195/api/devices/cameras/10 ()({"name":ZAP,"location_id":10,"direction":"entry","url":https://zap.example.com,"is_active":true})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/servers/10
  * Node Name: `http://host.docker.internal:5195/api/devices/servers/10 ()({"name":ZAP,"url":https://zap.example.com,"api_key":"John Doe","location_ids":[10],"is_active":true})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/employees/10
  * Node Name: `http://host.docker.internal:5195/api/employees/10 ()({"name":ZAP,"department":"John Doe","designation":"John Doe","monthly_salary":1.2,"role":"admin","is_active":true,"phone":9999999999,"employment_type":"full_time","reporting_manager_id":10,"profile_complete":true,"location_id":10,"agency_id":10,"pay_basis":"monthly","pay_rate":1.2,"division_id":10,"skill_grade":"unskilled","join_date":"1970-01-01","nationality":"John Doe","outdoor":true,"ramadan_hours":true,"device_user_id":"John Doe","multi_site":true,"language":en,"whatsapp_opt_in":true,"line_id":10,"empl)`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/employees/10/password
  * Node Name: `http://host.docker.internal:5195/api/employees/10/password ()({new_password})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/exits/10/last-day
  * Node Name: `http://host.docker.internal:5195/api/exits/10/last-day ()({last_day,shortfall})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/exits/settings
  * Node Name: `http://host.docker.internal:5195/api/exits/settings ()({notice_days:{John Doe},alumni_days})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/claims/10
  * Node Name: `http://host.docker.internal:5195/api/expenses/claims/10 ()({title,trip_id})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `409`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/claims/10
  * Node Name: `http://host.docker.internal:5195/api/expenses/claims/10 ()({title,trip_id})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/claims/10/lines/10
  * Node Name: `http://host.docker.internal:5195/api/expenses/claims/10/lines/10 ()({"date":"1970-01-01","category":"travel","description":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"merchant":"John Doe","amount":3,"currency":"John Doe","rate":1.2,"km":1.2,"vehicle":"car","days":10})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/policy%3Fentity_id=
  * Node Name: `http://host.docker.internal:5195/api/expenses/policy (entity_id)({categories:{John Doe},receipt_above,max_age_days,age_mode,receipt_mode,flag_weekends,km_rates:{},overrides:[],pay_now_default})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/face/settings
  * Node Name: `http://host.docker.internal:5195/api/face/settings ()({"url":https://zap.example.com,"api_key":"John Doe","camera_url":"John Doe","liveness_mode":"John Doe","liveness_threshold":1.2})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feedback/10/visibility
  * Node Name: `http://host.docker.internal:5195/api/feedback/10/visibility ()({is_public})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feedback/settings
  * Node Name: `http://host.docker.internal:5195/api/feedback/settings ()({values:[]})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/places/10
  * Node Name: `http://host.docker.internal:5195/api/field/places/10 ()({"name":ZAP,"address":688 Zaproxy Ridge,"latitude":1.2,"longitude":1.2,"radius_m":10,"entity_id":10,"is_active":true})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/settings
  * Node Name: `http://host.docker.internal:5195/api/field/settings ()({interval_min,keep_days,max_accuracy_m,max_speed_kmh,tile_url,tile_attribution,no_location_min,long_stop_min})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/staff-zone
  * Node Name: `http://host.docker.internal:5195/api/field/staff-zone ()({employee_ids:[],zone_id})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/staff-zone
  * Node Name: `http://host.docker.internal:5195/api/field/staff-zone ()({employee_ids:[{}],zone_id})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/staff/10
  * Node Name: `http://host.docker.internal:5195/api/field/staff/10 ()({enabled,vehicle})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/zones/10
  * Node Name: `http://host.docker.internal:5195/api/field/zones/10 ()({"name":ZAP,"latitude":1.2,"longitude":1.2,"radius_m":10,"entity_id":10,"is_active":true})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/staff/10
  * Node Name: `http://host.docker.internal:5195/api/gate/staff/10 ()({location_id})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gate/staff/10
  * Node Name: `http://host.docker.internal:5195/api/gate/staff/10 ()({location_id})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/goals/10
  * Node Name: `http://host.docker.internal:5195/api/goals/10 ()({"title":"John Doe","description":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"target_value":1.2,"weight":1.2,"due_date":"1970-01-01","status":"John Doe"})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/bank-file-settings
  * Node Name: `http://host.docker.internal:5195/api/gulf/bank-file-settings ()({entity_id,layout_id,debit_iban,bank_customer_id,mol_id})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/admin/categories/10
  * Node Name: `http://host.docker.internal:5195/api/help/admin/categories/10 ()({"name":ZAP,"description":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"icon":"John Doe","owners":{},"response_hours":1.2,"resolution_hours":1.2,"is_active":true,"confidential":true,"sort":10,"i18n":{}})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/articles/10
  * Node Name: `http://host.docker.internal:5195/api/help/articles/10 ()({title,body,category_id,status})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/settings
  * Node Name: `http://host.docker.internal:5195/api/help/settings ()({days:[],start,end,close_after_days})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/settings
  * Node Name: `http://host.docker.internal:5195/api/help/settings ()({days:[{}],start,end,close_after_days})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/hiring/code-series/10
  * Node Name: `http://host.docker.internal:5195/api/hiring/code-series/10 ()({prefix,with_year,digits,next_seq,is_active})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/hr-access-roles/10
  * Node Name: `http://host.docker.internal:5195/api/hr-access-roles/10 ()({"name":"ZAP","description":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"areas":{"John Doe":"John Doe"},"switches":{"John Doe":true}})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/hr-policies/10
  * Node Name: `http://host.docker.internal:5195/api/hr-policies/10 ()({"policy_name":"John Doe","category":"John Doe","description":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"effective_date":"1970-01-01","is_active":true,"resign_months":10})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/accounting
  * Node Name: `http://host.docker.internal:5195/api/integrations/accounting ()({ledgers:{John Doe},tally_cost_centres,cost_category})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10 ()({"kind":"John Doe","name":ZAP,"entity_id":10,"client_id":"John Doe","client_secret":"John Doe","data_centre":"John Doe","organization_id":"John Doe","sandbox":true,"tally_url":"John Doe","tally_company":"John Doe","tenant_id":"John Doe"})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("#set($engine=\"\")\n#set($proc=$engine.getClass().forName(\"java.lang.Runtime\").getRuntime().exec(\"sleep 15\"))\n#set($null=$proc.waitFor())\n${null}")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("#{%x(sleep 15)}")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("#{global.process.mainModule.require('child_process').execSync('sleep 15').toString()}")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("${@print(chr(122).chr(97).chr(112).chr(95).chr(116).chr(111).chr(107).chr(101).chr(110))}")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("${@print(chr(122).chr(97).chr(112).chr(95).chr(116).chr(111).chr(107).chr(101).chr(110))}\\")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("${__import__(\"subprocess\").check_output(\"sleep 15\", shell=True)}")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("'")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("'(")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("';print(chr(122).chr(97).chr(112).chr(95).chr(116).chr(111).chr(107).chr(101).chr(110));$var='")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("+response.write({0}*{1})+")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("2330932183231712238.owasp.org")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("5;URL='https://2330932183231712238.owasp.org'")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("5;URL='https://2330932183231712238.owasp.org/?John Doe'")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()(";")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()(";print(chr(122).chr(97).chr(112).chr(95).chr(116).chr(111).chr(107).chr(101).chr(110));")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("<!--")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("<!--#EXEC cmd=\"dir \\\"-->")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("<!--#EXEC cmd=\"ls /\"-->")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("<")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("<#assign ex=\"freemarker.template.utility.Execute\"?new()> ${ ex(\"sleep 15\") }")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("<%= global.process.mainModule.require('child_process').execSync('sleep 15').toString()%>")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("<%=%x(sleep 15)%>")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("<xsl:value-of select=\"document('http://host.docker.internal:22')\"/>")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("<xsl:value-of select=\"php:function('exec','erroneous_command 2>&amp;1')\"/>")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("<xsl:value-of select=\"system-property('xsl:vendor')\"/>")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("<xsl:value-of select=\"system-property('xsl:vendor')\"/><!--")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("<xsl:variable name=\"rtobject\" select=\"runtime:getRuntime()\"/>\n<xsl:variable name=\"process\" select=\"runtime:exec($rtobject,'erroneous_command')\"/>\n<xsl:variable name=\"waiting\" select=\"process:waitFor($process)\"/>\n<xsl:value-of select=\"$process\"/>")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("John Doe AND 1=1 -- ")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("John Doe AND 1=1")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("John Doe UNION ALL select NULL -- ")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("John Doe")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("John Doe&cat /etc/passwd&")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("John Doe&type %SYSTEMROOT%\\win.ini")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("John Doe' AND '1'='1")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("John Doe' AND '1'='1' -- ")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("John Doe' UNION ALL select NULL -- ")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("John Doe'")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("John Doe'&cat /etc/passwd&'")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("John Doe'&type %SYSTEMROOT%\\win.ini&'")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("John Doe'(")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("John Doe') UNION ALL select NULL -- ")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("John Doe';cat /etc/passwd;'")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("John Doe';get-help")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("John Doe'|type %SYSTEMROOT%\\win.ini")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("John Doe) UNION ALL select NULL -- ")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("John Doe;")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("John Doe;cat /etc/passwd;")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("John Doe;get-help #")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("John Doe;get-help")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("John Doe\" AND \"1\"=\"1")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("John Doe\" AND \"1\"=\"1\" -- ")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("John Doe\" UNION ALL select NULL -- ")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("John Doe\"")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("John Doe\"&cat /etc/passwd&\"")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("John Doe\"&type %SYSTEMROOT%\\win.ini&\"")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("John Doe\";cat /etc/passwd;\"")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("John Doe\";get-help")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("John Doe\"|type %SYSTEMROOT%\\win.ini")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("John Doe|type %SYSTEMROOT%\\win.ini")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("MdSHrbhDDdsaolfAqhAVZyJagPWZxGrbqhFvRVNHPABTvgtBmUjmTlLJGdAjogETERXVdknFOAmmaRflTpRKoeMTjdkcCQAJJCqrVZVuXJWRyqChLffqDpTOabcxnvFGZAlfwxJWvvRWvqvsSREiaPKOEcNBMvTYWVJDgpnASLEHAbNnrIBxailNjJarlDroDtHNigtUMDqDKxhmZMeClXUZpHdKZwtQMhPVONHAqHSyYSCqAjrcUtVuVNYohYRmmxRojruMciBGaBnBGJuYyvWGtwrHBvEjYqruYWUiQMUXbxGPAZcDuZHnYTGCiIgqBvWkRYBvnuTbVIudcQHXhmqvfOCKjcwWbHChqlhgeXOFRmDpcjJysoIKjxJrowKCyHPglAvRYCuFSgIOlqObrdqrBNPfiIJBLFOiXydBPGISROgpnVSEhJENbTlrcJZDFaJsYAHUHOquVsrcJvwamJXDwcfyMHCmABgnAZEsYEPORFEJaFljJhiwPynkRXq)`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("Set-cookie: Tamper=2b98d78c-639c-4aea-a996-abab2beb5d24")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("URL='http://2330932183231712238.owasp.org'")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("ZAP %1!s%2!s%3!s%4!s%5!s%6!s%7!s%8!s%9!s%10!s%11!s%12!s%13!s%14!s%15!s%16!s%17!s%18!s%19!s%20!s%21!n%22!n%23!n%24!n%25!n%26!n%27!n%28!n%29!n%30!n%31!n%32!n%33!n%34!n%35!n%36!n%37!n%38!n%39!n%40!n\n")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("ZAP")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("ZAP%n%s%n%s%n%s%n%s%n%s%n%s%n%s%n%s%n%s%n%s%n%s%n%s%n%s%n%s%n%s%n%s%n%s%n%s%n%s%n%s\n")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("\"")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("\"'")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("\"+response.write(48,492*648,729)+\"")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("\"/><xsl:value-of select=\"system-property('xsl:vendor')\"/><!--")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("\";print(chr(122).chr(97).chr(112).chr(95).chr(116).chr(111).chr(107).chr(101).chr(110));$var=\"")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("\"><!--#EXEC cmd=\"dir \\\"--><")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("\"><!--#EXEC cmd=\"ls /\"--><")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("]]>")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("any?\nSet-cookie: Tamper=2b98d78c-639c-4aea-a996-abab2beb5d24")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("any?\r\nSet-cookie: Tamper=2b98d78c-639c-4aea-a996-abab2beb5d24")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("any?\r\nSet-cookie: Tamper=2b98d78c-639c-4aea-a996-abab2beb5d24\r\n")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("any\nSet-cookie: Tamper=2b98d78c-639c-4aea-a996-abab2beb5d24")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("any\r\nSet-cookie: Tamper=2b98d78c-639c-4aea-a996-abab2beb5d24")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("any\r\nSet-cookie: Tamper=2b98d78c-639c-4aea-a996-abab2beb5d24\r\n")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("cat /etc/passwd")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("get-help")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("http://\\2330932183231712238.owasp.org")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("http://www.google.com")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("http://www.google.com/")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("http://www.google.com/search?q=ZAP")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("http://www.google.com:80/")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("http://www.google.com:80/search?q=ZAP")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("https://2330932183231712238%2eowasp%2eorg")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("https://2330932183231712238.owasp.org")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("https://2330932183231712238.owasp.org/?John Doe")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("https://\\2330932183231712238.owasp.org")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("response.write(48,492*648,729)")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("system-property('xsl:vendor')/>")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("type %SYSTEMROOT%\\win.ini")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("www.google.com")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("www.google.com/")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("www.google.com/search?q=ZAP")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("www.google.com:80/")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("www.google.com:80/search?q=ZAP")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("zj 8048*5006 zj")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("zj#set($x=5625*2000)${x}zj")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("zj#{4171*8814}zj")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("zj${3140*6684}zj")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("zj<%=5619*7903%>zj")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("zj<p th:text=\"${6824*8585}\"></p>zj")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("zj{#2588*9820}zj")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("zj{7401*9687}zj")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("zj{@5797*9826}zj")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("zj{@math key=\"2129\" method=\"multiply\" operand=\"8883\"/}zj")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("zj{{4094*1296}}zj")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("zj{{44700|add:21470}}zj")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("zj{{=1463*1279}}zj")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("zj{{print \"3101\" \"7572\"}}zj")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("{system(\"sleep 15\")}")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("{{= global.process.mainModule.require('child_process').execSync('sleep 15').toString() }}")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("{{\"\".__class__.__mro__[1].__subclasses__()[157].__repr__.__globals__.get(\"__builtins__\").get(\"__import__\")(\"subprocess\").check_output(\"sleep 15\")}}")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("{{__import__(\"subprocess\").check_output(\"sleep 15\", shell=True)}}")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map ()("{{range.constructor(\"return eval(\\\"global.process.mainModule.require('child_process').execSync('sleep 15').toString()\\\")\")()}}")`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/chat-channels/10
  * Node Name: `http://host.docker.internal:5195/api/integrations/chat-channels/10 ()({"kind":"John Doe","name":ZAP,"url":https://zap.example.com,"events":["John Doe"],"is_active":true})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/webhooks/10
  * Node Name: `http://host.docker.internal:5195/api/integrations/webhooks/10 ()({"name":ZAP,"url":https://zap.example.com,"events":["John Doe"],"is_active":true})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/internships/10
  * Node Name: `http://host.docker.internal:5195/api/internships/10 ()({"end_date":"1970-01-01","reason":"John Doe","mentor_id":10,"stipend":1.2,"college":{"name":ZAP,"course":"John Doe","coordinator_name":"John Doe","coordinator_email":"John Doe"},"college_reports":true,"trade":"John Doe","contract_no":"John Doe","contract_registered_on":"1970-01-01","note":"John Doe"})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/internships/10/goals
  * Node Name: `http://host.docker.internal:5195/api/internships/10/goals ()({goals:[]})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/internships/apprentice-seats/10
  * Node Name: `http://host.docker.internal:5195/api/internships/apprentice-seats/10 ()({quota_percent,stipend_floors:{John Doe}})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/internships/rules/10
  * Node Name: `http://host.docker.internal:5195/api/internships/rules/10 ()({stipend_pf,stipend_esi,stipend_tds,stipend_pt,intern_casual_days_per_month})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys/10
  * Node Name: `http://host.docker.internal:5195/api/journeys/10 ()({anchor_date,buddy_id,note})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys/10
  * Node Name: `http://host.docker.internal:5195/api/journeys/10 ()({anchor_date,buddy_id,note})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys/owners
  * Node Name: `http://host.docker.internal:5195/api/journeys/owners ()([{owner,location_id,person_id}..])`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys/templates/10
  * Node Name: `http://host.docker.internal:5195/api/journeys/templates/10 ()({"name":ZAP,"description":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"conditions":{},"is_active":true,"steps":[{"title":"John Doe","owner":"hr","offset_days":0,"required":true,"type":"checklist","help":"John Doe","config":{"John Doe":"John Doe"}}]})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/kiosks/10
  * Node Name: `http://host.docker.internal:5195/api/kiosks/10 ()({"name":ZAP,"location_id":10})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/courses/10
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/courses/10 ()({"title":"John Doe","description":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"category":"John Doe","est_minutes":10,"pass_mark":10,"max_attempts":10,"validity_months":10,"skill_id":10,"skill_level":10,"required_before_work":true,"is_active":true,"tr":{},"items":["John Doe"]})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/rules/10
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/rules/10 ()({course_id,who,entity_ids:[],location_ids:[{}],department_ids:[{}],designations:[],worker_types:[],due_days,starts_on,repeat,is_active})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/rules/10
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/rules/10 ()({course_id,who,entity_ids:[{}],location_ids:[],department_ids:[{}],designations:[],worker_types:[],due_days,starts_on,repeat,is_active})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/rules/10
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/rules/10 ()({course_id,who,entity_ids:[{}],location_ids:[{}],department_ids:[],designations:[],worker_types:[],due_days,starts_on,repeat,is_active})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/rules/10
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/rules/10 ()({course_id,who,entity_ids:[{}],location_ids:[{}],department_ids:[{}],designations:[],worker_types:[],due_days,starts_on,repeat,is_active})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/sessions/10
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/sessions/10 ()({course_id,trainer_id,trainer_name,location_id,venue,starts_at,minutes,notes,employee_ids:[]})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/sessions/10
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/sessions/10 ()({course_id,trainer_id,trainer_name,location_id,venue,starts_at,minutes,notes,employee_ids:[{}]})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/settings
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/settings ()({induction_before_work,induction_entity_ids:[]})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/settings
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/settings ()({induction_before_work,induction_entity_ids:[{}]})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/leaves/10/approve
  * Node Name: `http://host.docker.internal:5195/api/leaves/10/approve`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/leaves/10/reject
  * Node Name: `http://host.docker.internal:5195/api/leaves/10/reject ()({note})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/locations/10
  * Node Name: `http://host.docker.internal:5195/api/locations/10 ()({"latitude":1.2,"longitude":1.2,"radius_m":10,"polygon":[[1.2]],"geofence_mode":"off","geofence_applies_to":"in","name":ZAP,"timezone":"John Doe","is_default":true,"is_active":true,"entity_id":10,"state":Oklahoma,"is_factory":true})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/manpower/plans/10
  * Node Name: `http://host.docker.internal:5195/api/manpower/plans/10 ()({"entity_id":10,"fy_start":10,"start_month":10,"granularity":"month","name":ZAP,"note":"John Doe","lines":[{"department_id":10,"location_id":10,"designation":"John Doe","headcount":[10],"ctc_monthly":0,"note":"John Doe"}]})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/manpower/settings
  * Node Name: `http://host.docker.internal:5195/api/manpower/settings ()({levels:[{name,who,people:[]}],over_plan:{name,who,people:[{}]}})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/manpower/settings
  * Node Name: `http://host.docker.internal:5195/api/manpower/settings ()({levels:[{name,who,people:[{}]}],over_plan:{name,who,people:[]}})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/manpower/settings
  * Node Name: `http://host.docker.internal:5195/api/manpower/settings ()({levels:[{name,who,people:[{}]}],over_plan:{name,who,people:[{}]}})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/messaging/self-service
  * Node Name: `http://host.docker.internal:5195/api/messaging/self-service ()({enabled,features:{John Doe},keep_days,app_secret,new_verify_token})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/messaging/settings
  * Node Name: `http://host.docker.internal:5195/api/messaging/settings ()({"provider":"off","sms_via":"provider","india":{"mode":"msg91","pe_id":"John Doe","header":"John Doe","templates":{"John Doe":"John Doe"},"generic":{"method":"GET","url":https://zap.example.com,"body":"John Doe","content_type":"json","success_text":"John Doe"}},"india_key":"John Doe","android":{"url":https://zap.example.com,"username":"John Doe","limit_minute":10,"limit_day":10},"android_password":"John Doe","channel":"whatsapp","events":{"John Doe":true},"templates":{"John Doe":"John Doe"},"meta":{"phone_n)`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/oauth/apps/client_id
  * Node Name: `http://host.docker.internal:5195/api/oauth/apps/client_id ()({status,allow_write})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/oauth/settings
  * Node Name: `http://host.docker.internal:5195/api/oauth/settings ()({who_can_connect,registration_open})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/okrs/10
  * Node Name: `http://host.docker.internal:5195/api/okrs/10 ()({"title":"John Doe","description":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"level":"John Doe","owner_id":10,"department_id":10,"parent_id":10,"period":"John Doe","start_date":"1970-01-01","end_date":"1970-01-01","status":"John Doe","key_results":[{"title":"John Doe","description":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"category":"John Doe","target_value":1.2,"cu)`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/okrs/key-results/10
  * Node Name: `http://host.docker.internal:5195/api/okrs/key-results/10 ()({"title":"John Doe","description":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"category":"John Doe","target_value":1.2,"current_value":1.2,"unit":"John Doe","weight":1.2,"due_date":"1970-01-01","status":"John Doe"})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/one-on-ones/10
  * Node Name: `http://host.docker.internal:5195/api/one-on-ones/10 ()({report_id,scheduled_at,duration_minutes,cadence,agenda:[],shared_notes})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/one-on-ones/10
  * Node Name: `http://host.docker.internal:5195/api/one-on-ones/10 ()({report_id,scheduled_at,duration_minutes,cadence,agenda:[],shared_notes})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/one-on-ones/10/private-notes
  * Node Name: `http://host.docker.internal:5195/api/one-on-ones/10/private-notes ()({private_notes})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/org/divisions/10
  * Node Name: `http://host.docker.internal:5195/api/org/divisions/10 ()({"name":ZAP,"code":"John Doe","is_active":true})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/org/documents/10
  * Node Name: `http://host.docker.internal:5195/api/org/documents/10 ()({kind,number,issuing_country,issue_date,expiry_date,notes})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/org/entities/10
  * Node Name: `http://host.docker.internal:5195/api/org/entities/10 ()({"legal_name":"John Doe","currency":"John Doe","timezone":"John Doe","weekend_days":[10],"registration":{"John Doe":"John Doe"},"address":688 Zaproxy Ridge,"rules":{},"name":ZAP,"is_active":true})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/org/hr-access/10
  * Node Name: `http://host.docker.internal:5195/api/org/hr-access/10 ()({scopes:[{entity_id,division_id}]})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/pay-grades/10
  * Node Name: `http://host.docker.internal:5195/api/pay-grades/10 ()({"name":ZAP,"entity_id":10,"currency":"John Doe","min_pay":1.2,"mid_pay":1.2,"max_pay":1.2,"is_active":true})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/pay-revisions/10
  * Node Name: `http://host.docker.internal:5195/api/pay-revisions/10 ()({"name":ZAP,"entity_id":10,"effective_date":"1970-01-01","budget_kind":"John Doe","budget_value":1.2,"filters":{},"exclude_notice":true,"review_cycle_id":10,"matrix":{}})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/pay-revisions/10/lines/10
  * Node Name: `http://host.docker.internal:5195/api/pay-revisions/10/lines/10 ()({"proposed_pct":1.2,"new_pay":1.2,"new_grade_id":10,"new_designation":"John Doe","bonus":1.2,"bonus_month":"John Doe","comment":Zaproxy dolore alias impedit expedita quisquam.})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/10
  * Node Name: `http://host.docker.internal:5195/api/payees/10 ()({"name":ZAP,"pan":"John Doe","payee_type":"John Doe","category":"John Doe","email":zaproxy@example.com,"phone":9999999999,"gstin":"John Doe","bank_name":"John Doe","bank_account":"John Doe","bank_ifsc":"John Doe","entity_id":10,"is_active":true,"notes":"John Doe"})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/bills/10
  * Node Name: `http://host.docker.internal:5195/api/payees/bills/10 ()({payee_id,number,bill_date,category,amount,gst,tds_override,override_reason,entity_id,department,location_id,note,check_month})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/tds-rates/10
  * Node Name: `http://host.docker.internal:5195/api/payees/tds-rates/10 ()({rate,single_limit,yearly_limit,no_pan_rate,note})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/accounts
  * Node Name: `http://host.docker.internal:5195/api/payouts/accounts ()({entity_id,account_number,ifsc,bank_name,layout_id,provider,rzp_mode,rzp_key_id,rzp_key_secret,rzp_webhook_secret,rzp_account_number,per_person_limit,per_batch_limit,verify_accounts})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/layouts/10
  * Node Name: `http://host.docker.internal:5195/api/payouts/layouts/10 ()({"name":ZAP,"columns":["John Doe"],"separator":"John Doe","header_row":true,"total_row":true,"date_format":"John Doe","file_type":"John Doe","codes":{},"note":"John Doe","is_active":true})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/inputs/employee/10/days
  * Node Name: `http://host.docker.internal:5195/api/payroll/inputs/employee/10/days ()({year,month,days,reason})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/inputs/item/10
  * Node Name: `http://host.docker.internal:5195/api/payroll/inputs/item/10 ()({amount,label,note})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/cycles/10
  * Node Name: `http://host.docker.internal:5195/api/performance/cycles/10 ()({"name":ZAP,"period_start":"1970-01-01","period_end":"1970-01-01","template_id":10,"worker_template_id":10,"entity_ids":[10],"location_ids":[10],"department_ids":[10],"worker_type":"all","joined_before":"1970-01-01","self_review":true,"self_due":"1970-01-01","peer_due":"1970-01-01","manager_due":"1970-01-01","calibration_due":"1970-01-01","release_due":"1970-01-01","guideline":[10]})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/forms/10/manager
  * Node Name: `http://host.docker.internal:5195/api/performance/forms/10/manager ()({"ratings":{"John Doe":"John Doe"},"answers":{"John Doe":"John Doe"},"comment":Zaproxy dolore alias impedit expedita quisquam.,"proposed_rating":10,"potential":"John Doe","submit":false})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/forms/10/self
  * Node Name: `http://host.docker.internal:5195/api/performance/forms/10/self ()({ratings:{John Doe},goal_ratings:{John Doe},answers:{John Doe},submit})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/peers/10
  * Node Name: `http://host.docker.internal:5195/api/performance/peers/10 ()({"ratings":{"John Doe":"John Doe"},"comment":Zaproxy dolore alias impedit expedita quisquam.})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/templates/10
  * Node Name: `http://host.docker.internal:5195/api/performance/templates/10 ()({name,kind,scale_labels:[],competencies:[],questions:[],goals_weight,self_review,peer_feedback,is_active})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/preboarding/settings
  * Node Name: `http://host.docker.internal:5195/api/preboarding/settings ()({sections:{John Doe},documents:{John Doe:[]},min_age})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/breaches/10
  * Node Name: `http://host.docker.internal:5195/api/privacy/breaches/10 ()({"found_at":"John Doe","title":"John Doe","description":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"data_affected":["John Doe"],"people_count":10,"people_ids":[10],"severity":"low","kind":"privacy","reported_to_board_at":"John Doe","people_told_at":"John Doe","actions":"John Doe","status":"open"})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/notices/10
  * Node Name: `http://host.docker.internal:5195/api/privacy/notices/10 ()({title:{},body:{},purposes:[]})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/retention
  * Node Name: `http://host.docker.internal:5195/api/privacy/retention ()({enabled,rejected_candidate_months,unmatched_face_days,punch_photo_days,anonymise_after_years,pay_records_years,audit_log_years})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/probation/policies/10
  * Node Name: `http://host.docker.internal:5195/api/probation/policies/10 ()({employment_type,length_days,checkin_days:[],max_extension_days,notice_days,decision_lead_days,leave_after_confirmation,loans_after_confirmation,is_active})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/probation/policies/10
  * Node Name: `http://host.docker.internal:5195/api/probation/policies/10 ()({employment_type,length_days,checkin_days:[{}],max_extension_days,notice_days,decision_lead_days,leave_after_confirmation,loans_after_confirmation,is_active})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/join/token/sections/key
  * Node Name: `http://host.docker.internal:5195/api/public/join/token/sections/key ()({data:{John Doe}})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/applicants/10
  * Node Name: `http://host.docker.internal:5195/api/recruit/applicants/10 ()({"name":ZAP,"phone":9999999999,"email":zaproxy@example.com,"language":en,"city":East Romaineburgh,"experience_years":1.2,"current_employer":"John Doe","current_pay":1.2,"expected_pay":1.2,"notice_days":10,"skills":["John Doe"],"education":["John Doe"],"employers":["John Doe"],"certifications":["John Doe"],"languages":["John Doe"],"tags":["John Doe"],"notes":"John Doe","source":"careers","source_detail":"John Doe","agency_id":10,"referrer_id":10,"pool_consent":true})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/applications/10/answers
  * Node Name: `http://host.docker.internal:5195/api/recruit/applications/10/answers ()({answers:{John Doe}})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/accounts/channel%3Fentity_id=
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/accounts/channel (entity_id)({enabled,config:{John Doe}})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/posts/10
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/posts/10 ()({"status":"John Doe","url":https://zap.example.com,"cost":1.2,"currency":"John Doe","external_id":"John Doe"})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/10
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/10 ()({slot_id,starts_at,minutes,mode,place,interviewer_ids:[],notify})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/10
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/10 ()({slot_id,starts_at,minutes,mode,place,interviewer_ids:[{}],notify})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/10/scorecard
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/10/scorecard ()({ratings:[{criterion,score,note}],overall,recommendation,note,submit})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/drive-tokens/10
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/drive-tokens/10 ()({status,test_marks:{}})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/drives/10
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/drives/10 ()({title,vacancy_ids:[],day,starts,ends,capacity,venue,status})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/drives/10
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/drives/10 ()({title,vacancy_ids:[{}],day,starts,ends,capacity,venue,status})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/requisitions/10
  * Node Name: `http://host.docker.internal:5195/api/recruit/requisitions/10 ()({location_id,department_id,designation,headcount,grade_id,employment_type,budget_monthly,reason,replacing_id,justification,needed_by,template_id,approver_id})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/settings
  * Node Name: `http://host.docker.internal:5195/api/recruit/settings ()({pool_months,application_months,deletion_notice_hours,assistant_name,meera_knockout,consent_version,referral_wait_days,low_confidence,chat_per_hour})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/templates/10
  * Node Name: `http://host.docker.internal:5195/api/recruit/templates/10 ()({"name":ZAP,"designation":"John Doe","description":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"i18n":{},"questions":["John Doe"],"skills":["John Doe"],"rounds":["John Doe"],"experience_min":1.2,"education":"John Doe","grade_id":10,"entity_id":10,"is_active":true})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/vacancies/10
  * Node Name: `http://host.docker.internal:5195/api/recruit/vacancies/10 ()({"requisition_id":10,"template_id":10,"location_id":10,"department_id":10,"designation":"John Doe","title":"John Doe","description":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"i18n":{},"openings":10,"employment_type":"John Doe","shift_id":10,"grade_id":10,"pay_basis":"monthly","pay_min":1.2,"pay_target":1.2,"pay_max":1.2,"pay_disclosure":"none","notice_max_days":10,"experience_min":1.2,"education":"John Doe","questions":["John Doe"],"ski)`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/reports/10
  * Node Name: `http://host.docker.internal:5195/api/report-builder/reports/10 ()({"name":ZAP,"description":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"definition":{}})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/reports/10/schedule
  * Node Name: `http://host.docker.internal:5195/api/report-builder/reports/10/schedule ()({frequency,time,recipients:[],recipient_ids:[],format})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/reports/10/schedule
  * Node Name: `http://host.docker.internal:5195/api/report-builder/reports/10/schedule ()({frequency,time,recipients:[],recipient_ids:[],format})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/reports/10/share
  * Node Name: `http://host.docker.internal:5195/api/report-builder/reports/10/share ()({employee_ids:[],all_hr})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/reports/schedules/10
  * Node Name: `http://host.docker.internal:5195/api/reports/schedules/10 ()({"send_time":"John Doe","recipients":["John Doe"],"scope":"all","scope_id":10,"scope_value":"John Doe","name":ZAP,"frequency":"daily","is_active":true})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/salary/employees/10/structure
  * Node Name: `http://host.docker.internal:5195/api/salary/employees/10/structure ()({structure_id,from_month,ctc_annual,overrides:{},note})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/salary/structures/10
  * Node Name: `http://host.docker.internal:5195/api/salary/structures/10 ()({"name":ZAP,"entity_id":10,"description":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"components":["John Doe"],"is_active":true})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/scim/v2/Users/user_id
  * Node Name: `http://host.docker.internal:5195/api/scim/v2/Users/user_id`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/accounts
  * Node Name: `http://host.docker.internal:5195/api/security/accounts ()({allowed_domains:[],deliver_to,hr_must_use_app})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/codes
  * Node Name: `http://host.docker.internal:5195/api/security/codes ()({enabled,reset_enabled,channels:[],location_ids:[],entity_ids:[{}],deliver_to})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/codes
  * Node Name: `http://host.docker.internal:5195/api/security/codes ()({enabled,reset_enabled,channels:[],location_ids:[{}],entity_ids:[],deliver_to})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/codes
  * Node Name: `http://host.docker.internal:5195/api/security/codes ()({enabled,reset_enabled,channels:[],location_ids:[{}],entity_ids:[{}],deliver_to})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/policy
  * Node Name: `http://host.docker.internal:5195/api/security/policy ()({mfa_required_for_hr,mfa_grace_days,lockout_attempts,lockout_minutes,password_expiry_days,hr_must_use_app,allowed_domains:[]})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shifts/10
  * Node Name: `http://host.docker.internal:5195/api/shifts/10 ()({"name":ZAP,"start_time":"John Doe","end_time":"John Doe","grace_minutes":10,"lunch_start":"John Doe","lunch_end":"John Doe","checkout_from":"John Doe","half_day_minutes":10,"overtime_after_minutes":10,"overtime_multiplier":1.2,"holiday_ot_multiplier":1.2,"auto_break_minutes":10,"ot_min_minutes":10,"ot_round_minutes":10,"weekly_offs":[10],"is_default":true,"is_active":true})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shifts/roster/weekly-off
  * Node Name: `http://host.docker.internal:5195/api/shifts/roster/weekly-off ()({employee_id,date,is_off})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shifts/roster/weekly-off
  * Node Name: `http://host.docker.internal:5195/api/shifts/roster/weekly-off ()({employee_id,date,is_off})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/canteen
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/canteen ()({date,meal,price,employee_ids:[]})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/canteen
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/canteen ()({date,meal,price,employee_ids:[{}]})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/incidents/10
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/incidents/10 ()({actions,days_lost,status})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/lines/10
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/lines/10 ()({"name":ZAP,"location_id":10,"headcount":10,"requirements":[{"skill_id":10,"min_level":2,"count":3}],"is_active":true})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/piece-rates/10
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/piece-rates/10 ()({"name":ZAP,"unit":"John Doe","rate":1.2,"target_per_day":1.2,"incentive_rate":1.2,"is_active":true})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/production
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/production ()({date,line_id,entries:[{employee_id,piece_rate_id,quantity,rejected}]})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/skills/matrix
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/skills/matrix ()({employee_id,skill_id,level,certified_until})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/sso/admin/providers/10
  * Node Name: `http://host.docker.internal:5195/api/sso/admin/providers/10 ()({name,kind,issuer,client_id,client_secret,clear_secret,scopes,allowed_domains:[],password_off,is_active})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/surveys/admin/10
  * Node Name: `http://host.docker.internal:5195/api/surveys/admin/10 ()({title,template,kind,intro,anonymous,whatsapp,entity_ids:[],location_ids:[{}],department_ids:[{}],worker_type,opens_on,closes_on,repeat,questions:[]})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/surveys/admin/10
  * Node Name: `http://host.docker.internal:5195/api/surveys/admin/10 ()({title,template,kind,intro,anonymous,whatsapp,entity_ids:[{}],location_ids:[],department_ids:[{}],worker_type,opens_on,closes_on,repeat,questions:[]})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/surveys/admin/10
  * Node Name: `http://host.docker.internal:5195/api/surveys/admin/10 ()({title,template,kind,intro,anonymous,whatsapp,entity_ids:[{}],location_ids:[{}],department_ids:[],worker_type,opens_on,closes_on,repeat,questions:[]})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/surveys/admin/10
  * Node Name: `http://host.docker.internal:5195/api/surveys/admin/10 ()({title,template,kind,intro,anonymous,whatsapp,entity_ids:[{}],location_ids:[{}],department_ids:[{}],worker_type,opens_on,closes_on,repeat,questions:[]})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/surveys/admin/10/summary
  * Node Name: `http://host.docker.internal:5195/api/surveys/admin/10/summary ()({text})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/admins/10
  * Node Name: `http://host.docker.internal:5195/api/system/admins/10 ()({"name":ZAP,"hr_role":"full","company_ids":[10],"group":true})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/companies/10
  * Node Name: `http://host.docker.internal:5195/api/system/companies/10 ()({"legal_name":"John Doe","currency":"John Doe","timezone":"John Doe","weekend_days":[10],"registration":{"John Doe":"John Doe"},"address":688 Zaproxy Ridge,"rules":{},"name":ZAP,"is_active":true})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/factories/10
  * Node Name: `http://host.docker.internal:5195/api/system/factories/10 ()({"name":ZAP,"timezone":"John Doe","state":Oklahoma,"is_active":true})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tasks/10
  * Node Name: `http://host.docker.internal:5195/api/tasks/10 ()({"title":"John Doe","description":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"priority":"John Doe","due_date":"1970-01-01","status":"John Doe"})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/me%3Ffy=
  * Node Name: `http://host.docker.internal:5195/api/tax/me (fy)({regime,items:{},senior_self,senior_parents,rent:{},prev_employer:{}})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/rules%3Ffy=
  * Node Name: `http://host.docker.internal:5195/api/tax/rules (fy)({new:{},old:{},limits:{}})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/settings
  * Node Name: `http://host.docker.internal:5195/api/tax/settings ()({lock,proof_start,proof_end})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/v1/employees/code
  * Node Name: `http://host.docker.internal:5195/api/v1/employees/code ()({"name":ZAP,"email":zaproxy@example.com,"phone":9999999999,"designation":"John Doe","department":"John Doe","site":"John Doe","division":"John Doe","manager_code":"John Doe","shift":"John Doe","line":"John Doe","employment_type":"full_time","join_date":"1970-01-01","nationality":"John Doe","skill_grade":"unskilled","device_user_id":"John Doe","outdoor":true,"ramadan_hours":true,"multi_site":true,"language":en,"uan":"John Doe","pf_number":"John Doe","esic_ip":"John Doe","pan":"John Doe","bank_name":"John Doe)`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/vault/documents/10/share
  * Node Name: `http://host.docker.internal:5195/api/vault/documents/10/share ()({manager_ids:[]})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/vault/documents/10/share
  * Node Name: `http://host.docker.internal:5195/api/vault/documents/10/share ()({manager_ids:[{}]})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/workflow/automations/10
  * Node Name: `http://host.docker.internal:5195/api/workflow/automations/10 ()({"name":ZAP,"conditions":[{"field":"John Doe","op":"eq","value":"John Doe"}],"actions":[{"type":"notify","journey_kind":"onboarding","template_id":10,"to":"hr","title":"John Doe","message":Zaproxy alias impedit expedita quisquam pariatur exercitationem. Nemo rerum eveniet dolores rem quia dignissimos.,"due_in_days":10,"priority":"low","link":"John Doe"}],"is_active":true})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/workflow/sla
  * Node Name: `http://host.docker.internal:5195/api/workflow/sla ()({leave:{John Doe},overtime:{John Doe},correction:{John Doe}})`
  * Method: `PUT`
  * Parameter: ``
  * Attack: ``
  * Evidence: `403`
  * Other Info: ``


Instances: 2976

### Solution



### Reference



#### CWE Id: [ 388 ](https://cwe.mitre.org/data/definitions/388.html)


#### WASC Id: 20

#### Source ID: 4

### [ Authentication Request Identified ](https://www.zaproxy.org/docs/alerts/10111/)



##### Informational (High)

### Description

The given request has been identified as an authentication request. The 'Other Info' field contains a set of key=value lines which identify any relevant fields. If the request is in a context which has an Authentication Method set to "Auto-Detect" then this rule will change the authentication to match the request identified.

* URL: http://host.docker.internal:5195/api/auth/login
  * Node Name: `http://host.docker.internal:5195/api/auth/login ()({email,password,device_token})`
  * Method: `POST`
  * Parameter: `email`
  * Attack: ``
  * Evidence: `password`
  * Other Info: `userParam=email
userValue=zaproxy@example.com
passwordParam=password`
* URL: http://host.docker.internal:5195/api/system/auth/login
  * Node Name: `http://host.docker.internal:5195/api/system/auth/login ()({email,password})`
  * Method: `POST`
  * Parameter: `email`
  * Attack: ``
  * Evidence: `password`
  * Other Info: `userParam=email
userValue=zaproxy@example.com
passwordParam=password`


Instances: 2

### Solution

This is an informational alert rather than a vulnerability and so there is nothing to fix.

### Reference


* [ https://www.zaproxy.org/docs/desktop/addons/authentication-helper/auth-req-id/ ](https://www.zaproxy.org/docs/desktop/addons/authentication-helper/auth-req-id/)



#### Source ID: 3

### [ Information Disclosure - Sensitive Information in URL ](https://www.zaproxy.org/docs/alerts/10024/)



##### Informational (Medium)

### Description

The request appeared to contain sensitive information leaked in the URL. This can violate PCI and most organizational compliance policies. You can configure the list of strings for this check to add or remove values specific to your environment.

* URL: http://host.docker.internal:5195/api/candidates/check%3Fphone=9999999999&email=zaproxy@example.com&exclude_id=
  * Node Name: `http://host.docker.internal:5195/api/candidates/check (email,exclude_id,phone)`
  * Method: `GET`
  * Parameter: `email`
  * Attack: ``
  * Evidence: `zaproxy@example.com`
  * Other Info: `The URL contains email address(es).`
* URL: http://host.docker.internal:5195/api/compliance/form138.txt%3Ffy_start=10&quarter=10&entity_id=&note=&previous_token=
  * Node Name: `http://host.docker.internal:5195/api/compliance/form138.txt (entity_id,fy_start,note,previous_token,quarter)`
  * Method: `GET`
  * Parameter: `previous_token`
  * Attack: ``
  * Evidence: `previous_token`
  * Other Info: `The URL contains potentially sensitive information. The following string was found via the pattern: token
previous_token`
* URL: http://host.docker.internal:5195/api/compliance/form140.txt%3Ffy_start=10&quarter=10&entity_id=&note=&previous_token=
  * Node Name: `http://host.docker.internal:5195/api/compliance/form140.txt (entity_id,fy_start,note,previous_token,quarter)`
  * Method: `GET`
  * Parameter: `previous_token`
  * Attack: ``
  * Evidence: `previous_token`
  * Other Info: `The URL contains potentially sensitive information. The following string was found via the pattern: token
previous_token`
* URL: http://host.docker.internal:5195/api/public/careers/chat/history%3Ftoken=token&after=
  * Node Name: `http://host.docker.internal:5195/api/public/careers/chat/history (after,token)`
  * Method: `GET`
  * Parameter: `token`
  * Attack: ``
  * Evidence: `token`
  * Other Info: `The URL contains potentially sensitive information. The following string was found via the pattern: token
token`
* URL: http://host.docker.internal:5195/api/recruit/applicants/check%3Fphone=9999999999&email=zaproxy@example.com
  * Node Name: `http://host.docker.internal:5195/api/recruit/applicants/check (email,phone)`
  * Method: `GET`
  * Parameter: `email`
  * Attack: ``
  * Evidence: `zaproxy@example.com`
  * Other Info: `The URL contains email address(es).`

Instances: Systemic


### Solution

Do not pass sensitive information in URIs.

### Reference



#### CWE Id: [ 598 ](https://cwe.mitre.org/data/definitions/598.html)


#### WASC Id: 13

#### Source ID: 3

### [ Modern Web Application ](https://www.zaproxy.org/docs/alerts/10109/)



##### Informational (Medium)

### Description

The application appears to be a modern web application. If you need to explore it automatically then the Client Spider may well be more effective than the standard one.

* URL: http://host.docker.internal:5195/
  * Node Name: `http://host.docker.internal:5195/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `<script type="module" crossorigin src="/assets/index-Bi3QttXk.js"></script>`
  * Other Info: `No links have been found while there are scripts, which is an indication that this is a modern web application.`
* URL: http://host.docker.internal:5195/integrations%3Ftab=apps&connected=0&why=This%2520sign-in%2520link%2520is%2520old%253A%2520start%2520the%2520connection%2520again
  * Node Name: `http://host.docker.internal:5195/integrations (connected,tab,why)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `<script type="module" crossorigin src="/assets/index-Bi3QttXk.js"></script>`
  * Other Info: `No links have been found while there are scripts, which is an indication that this is a modern web application.`


Instances: 2

### Solution

This is an informational alert and so no changes are required.

### Reference




#### Source ID: 3

### [ Non-Storable Content ](https://www.zaproxy.org/docs/alerts/10049/)



##### Informational (Medium)

### Description

The response contents are not storable by caching components such as proxy servers. If the response does not contain sensitive, personal or user-specific information, it may benefit from being stored and cached, to improve performance.

* URL: http://host.docker.internal:5195/api/auth/portal-config
  * Node Name: `http://host.docker.internal:5195/api/auth/portal-config`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `authorization:`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/change-password
  * Node Name: `http://host.docker.internal:5195/api/auth/change-password ()({current_password,new_password})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `authorization:`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/mfa/verify
  * Node Name: `http://host.docker.internal:5195/api/auth/mfa/verify ()({mfa_token,code,recovery_code,remember_device,method})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `authorization:`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/password/reset
  * Node Name: `http://host.docker.internal:5195/api/auth/password/reset ()({reset_token,new_password})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `authorization:`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/register
  * Node Name: `http://host.docker.internal:5195/api/auth/register ()({name,email,password,phone,department,designation,code})`
  * Method: `POST`
  * Parameter: ``
  * Attack: ``
  * Evidence: `authorization:`
  * Other Info: ``

Instances: Systemic


### Solution

The content may be marked as storable by ensuring that the following conditions are satisfied:
The request method must be understood by the cache and defined as being cacheable ("GET", "HEAD", and "POST" are currently defined as cacheable)
The response status code must be understood by the cache (one of the 1XX, 2XX, 3XX, 4XX, or 5XX response classes are generally understood)
The "no-store" cache directive must not appear in the request or response header fields
For caching by "shared" caches such as "proxy" caches, the "private" response directive must not appear in the response
For caching by "shared" caches such as "proxy" caches, the "Authorization" header field must not appear in the request, unless the response explicitly allows it (using one of the "must-revalidate", "public", or "s-maxage" Cache-Control response directives)
In addition to the conditions above, at least one of the following conditions must also be satisfied by the response:
It must contain an "Expires" header field
It must contain a "max-age" response directive
For "shared" caches such as "proxy" caches, it must contain a "s-maxage" response directive
It must contain a "Cache Control Extension" that allows it to be cached
It must have a status code that is defined as cacheable by default (200, 203, 204, 206, 300, 301, 404, 405, 410, 414, 501).

### Reference


* [ https://datatracker.ietf.org/doc/html/rfc7234 ](https://datatracker.ietf.org/doc/html/rfc7234)
* [ https://datatracker.ietf.org/doc/html/rfc7231 ](https://datatracker.ietf.org/doc/html/rfc7231)
* [ https://www.w3.org/Protocols/rfc2616/rfc2616-sec13.html ](https://www.w3.org/Protocols/rfc2616/rfc2616-sec13.html)


#### CWE Id: [ 524 ](https://cwe.mitre.org/data/definitions/524.html)


#### WASC Id: 13

#### Source ID: 3


