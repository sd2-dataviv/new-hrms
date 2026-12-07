# ZAP Scanning Report

ZAP by [Checkmarx](https://checkmarx.com/).


## Summary of Alerts

| Risk Level | Number of Alerts |
| --- | --- |
| High | 1 |
| Medium | 1 |
| Low | 4 |
| Informational | 4 |




## Insights

| Level | Reason | Site | Description | Statistic |
| --- | --- | --- | --- | --- |
| Medium | Exceeded High | http://host.docker.internal:5195 | Percentage of responses with status code 4xx | 89 % |
| Info | Informational |  | Percentage of network failures | 1 % |
| Info | Informational | http://host.docker.internal:5195 | Percentage of responses with status code 2xx | 9 % |
| Info | Informational | http://host.docker.internal:5195 | Percentage of endpoints with content type application/json | 23 % |
| Info | Informational | http://host.docker.internal:5195 | Percentage of endpoints with content type application/problem+json | 72 % |
| Info | Informational | http://host.docker.internal:5195 | Percentage of endpoints with content type text/html | 1 % |
| Info | Informational | http://host.docker.internal:5195 | Percentage of endpoints with method GET | 100 % |
| Info | Informational | http://host.docker.internal:5195 | Count of total endpoints | 1,334    |
| Info | Exceeded Low | http://host.docker.internal:5195 | Percentage of slow responses | 9 % |







## Alerts

| Name | Risk Level | Number of Instances |
| --- | --- | --- |
| PII Disclosure | High | 1 |
| CSP: style-src unsafe-inline | Medium | 2 |
| A Server Error response code was returned by the server | Low | 22 |
| Cross-Origin-Embedder-Policy Header Missing or Invalid | Low | 3 |
| Private IP Disclosure | Low | 9 |
| Unexpected Content-Type was returned | Low | 34 |
| A Client Error response code was returned by the server | Informational | 1051 |
| Information Disclosure - Sensitive Information in URL | Informational | Systemic |
| Modern Web Application | Informational | 2 |
| Non-Storable Content | Informational | Systemic |




## Alert Detail



### [ PII Disclosure ](https://www.zaproxy.org/docs/alerts/10062/)



##### High (High)

### Description

The response contains Personally Identifiable Information, such as CC number, SSN and similar sensitive data.

* URL: http://host.docker.internal:5195/api/compliance/employees/10/statutory
  * Node Name: `http://host.docker.internal:5195/api/compliance/employees/10/statutory`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `58939494821416`
  * Other Info: `Credit Card Type detected: Maestro
Bank Identification Number: 589394
Brand: EBT
Category: PERSONAL
Issuer: `


Instances: 1

### Solution

Check the response for the potential presence of personally identifiable information (PII), ensure nothing sensitive is leaked by the application.

### Reference



#### CWE Id: [ 359 ](https://cwe.mitre.org/data/definitions/359.html)


#### WASC Id: 13

#### Source ID: 3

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

* URL: http://host.docker.internal:5195/api/assets/people%3Fq=%2500
  * Node Name: `http://host.docker.internal:5195/api/assets/people (q)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `500`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/changes%3Fstatus=%2500
  * Node Name: `http://host.docker.internal:5195/api/benefits/changes (status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `500`
  * Other Info: ``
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
* URL: http://host.docker.internal:5195/api/gate/hosts%3Fq=%2500
  * Node Name: `http://host.docker.internal:5195/api/gate/hosts (q)`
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
* URL: http://host.docker.internal:5195/api/iclock/cdata%3FSN=4711031957260843550.owasp.org
  * Node Name: `http://host.docker.internal:5195/api/iclock/cdata (SN)`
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
* URL: http://host.docker.internal:5195/api/journeys/templates%3Fkind=%2500
  * Node Name: `http://host.docker.internal:5195/api/journeys/templates (kind)`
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
* URL: http://host.docker.internal:5195/api/payouts/batches%3Fstatus=%2500
  * Node Name: `http://host.docker.internal:5195/api/payouts/batches (status)`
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
* URL: http://host.docker.internal:5195/api/recruit/applicants/check%3Fphone=9999999999&email=%2500
  * Node Name: `http://host.docker.internal:5195/api/recruit/applicants/check (email,phone)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `500`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/mail%3Fstatus=%2500&limit=200
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/mail (limit,status)`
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


Instances: 22

### Solution



### Reference



#### CWE Id: [ 388 ](https://cwe.mitre.org/data/definitions/388.html)


#### WASC Id: 20

#### Source ID: 4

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

* URL: http://host.docker.internal:5195/api/agreements/10
  * Node Name: `http://host.docker.internal:5195/api/agreements/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `172.21.0.1`
  * Other Info: `172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
`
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
* URL: http://host.docker.internal:5195/api/audit/security-events%3Flimit=50
  * Node Name: `http://host.docker.internal:5195/api/audit/security-events (limit)`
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
`
* URL: http://host.docker.internal:5195/api/devices/biometric
  * Node Name: `http://host.docker.internal:5195/api/devices/biometric`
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
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
172.21.0.1
192.168.20.41
`
* URL: http://host.docker.internal:5195/api/devices/cameras
  * Node Name: `http://host.docker.internal:5195/api/devices/cameras`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `192.168.10.31:554`
  * Other Info: `192.168.10.31:554
192.168.10.21:554
192.168.10.22:554
`
* URL: http://host.docker.internal:5195/api/notifications/me%3Funread_only=false&limit=50
  * Node Name: `http://host.docker.internal:5195/api/notifications/me (limit,unread_only)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `172.21.0.1`
  * Other Info: `172.21.0.1
`
* URL: http://host.docker.internal:5195/api/security/employees/10
  * Node Name: `http://host.docker.internal:5195/api/security/employees/10`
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


Instances: 9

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

A Content-Type of text/csv was returned by the server.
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
* URL: http://host.docker.internal:5195/5198430264488586567
  * Node Name: `http://host.docker.internal:5195/5198430264488586567`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `text/html`
  * Other Info: ``
* URL: http://host.docker.internal:5195/8841286210117975037
  * Node Name: `http://host.docker.internal:5195/8841286210117975037`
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
* URL: http://host.docker.internal:5195/api/learning/assignments/10/certificate.pdf%3F=
  * Node Name: `http://host.docker.internal:5195/api/learning/assignments/10/certificate.pdf`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `application/pdf`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/assignments/10/certificate.pdf%3Flang=en
  * Node Name: `http://host.docker.internal:5195/api/learning/assignments/10/certificate.pdf (lang)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `application/pdf`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/batches/10/file
  * Node Name: `http://host.docker.internal:5195/api/payouts/batches/10/file`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `text/csv`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/record/10/payslip.pdf%3F=
  * Node Name: `http://host.docker.internal:5195/api/payroll/record/10/payslip.pdf`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `application/pdf`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/record/10/payslip.pdf%3Flang=en
  * Node Name: `http://host.docker.internal:5195/api/payroll/record/10/payslip.pdf (lang)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `application/pdf`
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
* URL: http://host.docker.internal:5195/api/tax/statement/10.pdf%3F=
  * Node Name: `http://host.docker.internal:5195/api/tax/statement/10.pdf`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `application/pdf`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/statement/10.pdf%3Ffy=
  * Node Name: `http://host.docker.internal:5195/api/tax/statement/10.pdf (fy)`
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


Instances: 34

### Solution



### Reference




#### Source ID: 4

### [ A Client Error response code was returned by the server ](https://www.zaproxy.org/docs/alerts/100000/)



##### Informational (High)

### Description

A response code of 422 was returned by the server.
This may indicate that the application is failing to handle unexpected input correctly.
Raised by the 'Alert on HTTP Response Code Error' script

* URL: http://host.docker.internal:5195/api/
  * Node Name: `http://host.docker.internal:5195/api/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/300585623721445188
  * Node Name: `http://host.docker.internal:5195/api/300585623721445188`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/access-reviews/10
  * Node Name: `http://host.docker.internal:5195/api/access-reviews/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/access-reviews/10%3Fwho=&pending=false&q=
  * Node Name: `http://host.docker.internal:5195/api/access-reviews/10 (pending,q,who)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/access-reviews/10/3940581658507662923
  * Node Name: `http://host.docker.internal:5195/api/access-reviews/10/3940581658507662923`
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
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/access-reviews/2984027523072004205
  * Node Name: `http://host.docker.internal:5195/api/access-reviews/2984027523072004205`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/advances%3Fstatus=&year=&month=
  * Node Name: `http://host.docker.internal:5195/api/advances (month,status,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/advances/2615505897663314456
  * Node Name: `http://host.docker.internal:5195/api/advances/2615505897663314456`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/advances/not-computed%3F=&month=10
  * Node Name: `http://host.docker.internal:5195/api/advances/not-computed (month)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/advances/not-computed%3Fyear=http%253A%252F%252Fwww.google.com%252F&month=10
  * Node Name: `http://host.docker.internal:5195/api/advances/not-computed (month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/advances/not-computed%3Fyear=10&=
  * Node Name: `http://host.docker.internal:5195/api/advances/not-computed (year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/advances/settings%3Fentity_id=
  * Node Name: `http://host.docker.internal:5195/api/advances/settings (entity_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agencies/10
  * Node Name: `http://host.docker.internal:5195/api/agencies/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agencies/10/7469953517961183193
  * Node Name: `http://host.docker.internal:5195/api/agencies/10/7469953517961183193`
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
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agencies/10/summary.xlsx%3Fyear=&month=
  * Node Name: `http://host.docker.internal:5195/api/agencies/10/summary.xlsx (month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agencies/1167310629771982009
  * Node Name: `http://host.docker.internal:5195/api/agencies/1167310629771982009`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements%3Fstatus=&kind=&q=&batch=&employee_id=&candidate_id=&payee_id=&limit=200
  * Node Name: `http://host.docker.internal:5195/api/agreements (batch,candidate_id,employee_id,kind,limit,payee_id,q,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/10/3599980372601525599
  * Node Name: `http://host.docker.internal:5195/api/agreements/10/3599980372601525599`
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
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/10/final
  * Node Name: `http://host.docker.internal:5195/api/agreements/10/final`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/10/pages
  * Node Name: `http://host.docker.internal:5195/api/agreements/10/pages`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/10/pages/10
  * Node Name: `http://host.docker.internal:5195/api/agreements/10/pages/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/10/pages/6085987259911031000
  * Node Name: `http://host.docker.internal:5195/api/agreements/10/pages/6085987259911031000`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/1151038057665557915
  * Node Name: `http://host.docker.internal:5195/api/agreements/1151038057665557915`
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
* URL: http://host.docker.internal:5195/api/agreements/mine/10/3584419539864537570
  * Node Name: `http://host.docker.internal:5195/api/agreements/mine/10/3584419539864537570`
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
* URL: http://host.docker.internal:5195/api/agreements/mine/10/pages/9199381153019120233
  * Node Name: `http://host.docker.internal:5195/api/agreements/mine/10/pages/9199381153019120233`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/mine/8469095604178488611
  * Node Name: `http://host.docker.internal:5195/api/agreements/mine/8469095604178488611`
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
* URL: http://host.docker.internal:5195/api/agreements/starters/5395468954002905742
  * Node Name: `http://host.docker.internal:5195/api/agreements/starters/5395468954002905742`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/starters/key
  * Node Name: `http://host.docker.internal:5195/api/agreements/starters/key`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/agreements/templates%3Factive=
  * Node Name: `http://host.docker.internal:5195/api/agreements/templates (active)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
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
* URL: http://host.docker.internal:5195/api/ai/2623413156665387621
  * Node Name: `http://host.docker.internal:5195/api/ai/2623413156665387621`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/ai/insights%3Fdays=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/ai/insights (days)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/ai/settings%3Frefresh=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/ai/settings (refresh)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/ai/traces%3Fdays=7&only=&limit=100
  * Node Name: `http://host.docker.internal:5195/api/ai/traces (days,limit,only)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/ai/traces/2746769188112935641
  * Node Name: `http://host.docker.internal:5195/api/ai/traces/2746769188112935641`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/ai/traces/trace_id
  * Node Name: `http://host.docker.internal:5195/api/ai/traces/trace_id`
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
* URL: http://host.docker.internal:5195/api/alerts/2005614816693814220
  * Node Name: `http://host.docker.internal:5195/api/alerts/2005614816693814220`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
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
* URL: http://host.docker.internal:5195/api/analytics/2989502458187379213
  * Node Name: `http://host.docker.internal:5195/api/analytics/2989502458187379213`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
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
* URL: http://host.docker.internal:5195/api/analytics/me/7856581589439195265
  * Node Name: `http://host.docker.internal:5195/api/analytics/me/7856581589439195265`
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
* URL: http://host.docker.internal:5195/api/analytics/org/6070701195209620493
  * Node Name: `http://host.docker.internal:5195/api/analytics/org/6070701195209620493`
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
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/analytics/org/headcount%3Fdepartment=&designation=&employment_type=&manager_id=&active_only=true
  * Node Name: `http://host.docker.internal:5195/api/analytics/org/headcount (active_only,department,designation,employment_type,manager_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/analytics/org/leave%3Fyear=10&department=&designation=&employment_type=&manager_id=&active_only=true
  * Node Name: `http://host.docker.internal:5195/api/analytics/org/leave (active_only,department,designation,employment_type,manager_id,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/analytics/productivity%3Fmonth=http%253A%252F%252Fwww.google.com%252F&year=10
  * Node Name: `http://host.docker.internal:5195/api/analytics/productivity (month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/assets%3Fq=&category_id=&status=&location_id=&holder_id=&soon=false
  * Node Name: `http://host.docker.internal:5195/api/assets (category_id,holder_id,location_id,q,soon,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/assets/2036223378060920547
  * Node Name: `http://host.docker.internal:5195/api/assets/2036223378060920547`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/assets/labels.pdf%3Fids=ids
  * Node Name: `http://host.docker.internal:5195/api/assets/labels.pdf (ids)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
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
* URL: http://host.docker.internal:5195/api/attendance/2432468771495801397
  * Node Name: `http://host.docker.internal:5195/api/attendance/2432468771495801397`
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
* URL: http://host.docker.internal:5195/api/attendance/monthly-report/531907619763676027
  * Node Name: `http://host.docker.internal:5195/api/attendance/monthly-report/531907619763676027`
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
* URL: http://host.docker.internal:5195/api/attendance/punches/10/1984361273082249728
  * Node Name: `http://host.docker.internal:5195/api/attendance/punches/10/1984361273082249728`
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
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/attendance/punches/5242748633667025197
  * Node Name: `http://host.docker.internal:5195/api/attendance/punches/5242748633667025197`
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
* URL: http://host.docker.internal:5195/api/attendance/summary/7092984643421254919
  * Node Name: `http://host.docker.internal:5195/api/attendance/summary/7092984643421254919`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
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
* URL: http://host.docker.internal:5195/api/audit/6767218679254922325
  * Node Name: `http://host.docker.internal:5195/api/audit/6767218679254922325`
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
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/audit/security-events%3Flimit=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/audit/security-events (limit)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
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
* URL: http://host.docker.internal:5195/api/auth/7807005929903852948
  * Node Name: `http://host.docker.internal:5195/api/auth/7807005929903852948`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/password-link%3F=
  * Node Name: `http://host.docker.internal:5195/api/auth/password-link`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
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
* URL: http://host.docker.internal:5195/api/awards/10/6558731539732142013
  * Node Name: `http://host.docker.internal:5195/api/awards/10/6558731539732142013`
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
* URL: http://host.docker.internal:5195/api/awards/4135276713322247392
  * Node Name: `http://host.docker.internal:5195/api/awards/4135276713322247392`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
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
* URL: http://host.docker.internal:5195/api/benchmarks/8424715297238662925
  * Node Name: `http://host.docker.internal:5195/api/benchmarks/8424715297238662925`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benchmarks/attrition%3Fmonths=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/benchmarks/attrition (months)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benchmarks/equity%3Fby=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/benchmarks/equity (by)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benchmarks/export%3Fby=site&entity_id=
  * Node Name: `http://host.docker.internal:5195/api/benchmarks/export (by,entity_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benchmarks/people%3Fdesignation=designation&location_id=&grade_id=
  * Node Name: `http://host.docker.internal:5195/api/benchmarks/people (designation,grade_id,location_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benchmarks/roles%3Fby=site&entity_id=
  * Node Name: `http://host.docker.internal:5195/api/benchmarks/roles (by,entity_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benchmarks/sites%3F=
  * Node Name: `http://host.docker.internal:5195/api/benchmarks/sites`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benchmarks/sources/10
  * Node Name: `http://host.docker.internal:5195/api/benchmarks/sources/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benchmarks/sources/10/7470620609713036407
  * Node Name: `http://host.docker.internal:5195/api/benchmarks/sources/10/7470620609713036407`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benchmarks/sources/7253475546372711858
  * Node Name: `http://host.docker.internal:5195/api/benchmarks/sources/7253475546372711858`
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
* URL: http://host.docker.internal:5195/api/benefits/5245982294941081416
  * Node Name: `http://host.docker.internal:5195/api/benefits/5245982294941081416`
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
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/cards%3Fplan_id=10
  * Node Name: `http://host.docker.internal:5195/api/benefits/cards (plan_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/cards%3Fplan_id=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/benefits/cards (plan_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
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
* URL: http://host.docker.internal:5195/api/benefits/cards/10/4631228073296059668
  * Node Name: `http://host.docker.internal:5195/api/benefits/cards/10/4631228073296059668`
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
* URL: http://host.docker.internal:5195/api/benefits/cards/8291293432133437371
  * Node Name: `http://host.docker.internal:5195/api/benefits/cards/8291293432133437371`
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
* URL: http://host.docker.internal:5195/api/benefits/employees/10/7801946442622820727
  * Node Name: `http://host.docker.internal:5195/api/benefits/employees/10/7801946442622820727`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/employees/4526369948676214091
  * Node Name: `http://host.docker.internal:5195/api/benefits/employees/4526369948676214091`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/endorsements%3Fplan_id=10&year=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/benefits/endorsements (month,plan_id,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/endorsements%3Fplan_id=http%253A%252F%252Fwww.google.com%252F&year=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/benefits/endorsements (month,plan_id,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/endorsements.xlsx%3Fplan_id=10&year=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/benefits/endorsements.xlsx (month,plan_id,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/endorsements.xlsx%3Fplan_id=http%253A%252F%252Fwww.google.com%252F&year=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/benefits/endorsements.xlsx (month,plan_id,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/members%3Fplan_id=10
  * Node Name: `http://host.docker.internal:5195/api/benefits/members (plan_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/members%3Fplan_id=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/benefits/members (plan_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/plans/10
  * Node Name: `http://host.docker.internal:5195/api/benefits/plans/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/plans/10/7224574613269456247
  * Node Name: `http://host.docker.internal:5195/api/benefits/plans/10/7224574613269456247`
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
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/benefits/plans/6253456653488902426
  * Node Name: `http://host.docker.internal:5195/api/benefits/plans/6253456653488902426`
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
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/billing
  * Node Name: `http://host.docker.internal:5195/api/billing`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/candidates%3Fstatus=&location_id=&q=&joining_from=&joining_to=
  * Node Name: `http://host.docker.internal:5195/api/candidates (joining_from,joining_to,location_id,q,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/candidates/10/4272071786599964840
  * Node Name: `http://host.docker.internal:5195/api/candidates/10/4272071786599964840`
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
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/candidates/10/files/8951693656137917702
  * Node Name: `http://host.docker.internal:5195/api/candidates/10/files/8951693656137917702`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/candidates/4445423521371936979
  * Node Name: `http://host.docker.internal:5195/api/candidates/4445423521371936979`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/candidates/check%3Fphone=9999999999&email=zaproxy@example.com&exclude_id=
  * Node Name: `http://host.docker.internal:5195/api/candidates/check (email,exclude_id,phone)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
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
* URL: http://host.docker.internal:5195/api/cloud/5387030441028769175
  * Node Name: `http://host.docker.internal:5195/api/cloud/5387030441028769175`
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
* URL: http://host.docker.internal:5195/api/compliance/1147232410404016454
  * Node Name: `http://host.docker.internal:5195/api/compliance/1147232410404016454`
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
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/bonus%3Ffy=10
  * Node Name: `http://host.docker.internal:5195/api/compliance/bonus (fy)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/bonus.xlsx%3Ffy=10
  * Node Name: `http://host.docker.internal:5195/api/compliance/bonus.xlsx (fy)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/calendar%3F=&month=10
  * Node Name: `http://host.docker.internal:5195/api/compliance/calendar (month)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/calendar%3Fyear=http%253A%252F%252Fwww.google.com%252F&month=10
  * Node Name: `http://host.docker.internal:5195/api/compliance/calendar (month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/calendar%3Fyear=10&=
  * Node Name: `http://host.docker.internal:5195/api/compliance/calendar (year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/cash-register.xlsx%3Fyear=10&month=10&entity_id=
  * Node Name: `http://host.docker.internal:5195/api/compliance/cash-register.xlsx (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/challans
  * Node Name: `http://host.docker.internal:5195/api/compliance/challans`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/challans%3Fyear=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/compliance/challans (month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `400`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/challans%3Fyear=http%253A%252F%252Fwww.google.com%252F&month=10
  * Node Name: `http://host.docker.internal:5195/api/compliance/challans (month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/challans/10
  * Node Name: `http://host.docker.internal:5195/api/compliance/challans/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/challans/10/2129210459865150727
  * Node Name: `http://host.docker.internal:5195/api/compliance/challans/10/2129210459865150727`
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
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/challans/6549125766801567728
  * Node Name: `http://host.docker.internal:5195/api/compliance/challans/6549125766801567728`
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
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/cross-checks%3Ffy_start=10&quarter=10
  * Node Name: `http://host.docker.internal:5195/api/compliance/cross-checks (fy_start,quarter)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `400`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/cross-checks%3Ffy_start=http%253A%252F%252Fwww.google.com%252F&quarter=10
  * Node Name: `http://host.docker.internal:5195/api/compliance/cross-checks (fy_start,quarter)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/cross-checks-ns%3Ffy_start=10&quarter=10
  * Node Name: `http://host.docker.internal:5195/api/compliance/cross-checks-ns (fy_start,quarter)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `400`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/cross-checks-ns%3Ffy_start=http%253A%252F%252Fwww.google.com%252F&quarter=10
  * Node Name: `http://host.docker.internal:5195/api/compliance/cross-checks-ns (fy_start,quarter)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/deductions%3Fyear=10&month=10&employee_id=
  * Node Name: `http://host.docker.internal:5195/api/compliance/deductions (employee_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/due-soon%3Fdays=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/compliance/due-soon (days)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/dues%3Fyear=&month=&kind=&status=&entity_id=
  * Node Name: `http://host.docker.internal:5195/api/compliance/dues (entity_id,kind,month,status,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/dues/8548542432700561919
  * Node Name: `http://host.docker.internal:5195/api/compliance/dues/8548542432700561919`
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
* URL: http://host.docker.internal:5195/api/compliance/dues/challans/10/6873867695825743834
  * Node Name: `http://host.docker.internal:5195/api/compliance/dues/challans/10/6873867695825743834`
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
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/dues/challans/4675906624610182436
  * Node Name: `http://host.docker.internal:5195/api/compliance/dues/challans/4675906624610182436`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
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
* URL: http://host.docker.internal:5195/api/compliance/employees/10/3734208506689038002
  * Node Name: `http://host.docker.internal:5195/api/compliance/employees/10/3734208506689038002`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/employees/2267215886735171275
  * Node Name: `http://host.docker.internal:5195/api/compliance/employees/2267215886735171275`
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
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/factory-limits%3Fyear=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/compliance/factory-limits (month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `400`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/factory-limits%3Fyear=http%253A%252F%252Fwww.google.com%252F&month=10
  * Node Name: `http://host.docker.internal:5195/api/compliance/factory-limits (month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/files%3Fyear=10&month=10&entity_id=
  * Node Name: `http://host.docker.internal:5195/api/compliance/files (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/form138.txt%3Ffy_start=10&quarter=10&entity_id=&note=&previous_token=
  * Node Name: `http://host.docker.internal:5195/api/compliance/form138.txt (entity_id,fy_start,note,previous_token,quarter)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/form140.txt%3Ffy_start=10&quarter=10&entity_id=&note=&previous_token=
  * Node Name: `http://host.docker.internal:5195/api/compliance/form140.txt (entity_id,fy_start,note,previous_token,quarter)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/loans%3Femployee_id=&status=
  * Node Name: `http://host.docker.internal:5195/api/compliance/loans (employee_id,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/pf-ecr.txt%3Fyear=10&month=10&entity_id=
  * Node Name: `http://host.docker.internal:5195/api/compliance/pf-ecr.txt (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/pt-exemptions%3F=
  * Node Name: `http://host.docker.internal:5195/api/compliance/pt-exemptions`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/pt-exemptions%3Femployee_id=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/compliance/pt-exemptions (employee_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/pt-summary.xlsx%3F=&month=10
  * Node Name: `http://host.docker.internal:5195/api/compliance/pt-summary.xlsx (month)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/pt-summary.xlsx%3Fyear=http%253A%252F%252Fwww.google.com%252F&month=10
  * Node Name: `http://host.docker.internal:5195/api/compliance/pt-summary.xlsx (month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/pt-summary.xlsx%3Fyear=10&=
  * Node Name: `http://host.docker.internal:5195/api/compliance/pt-summary.xlsx (year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/rates%3Fkind=
  * Node Name: `http://host.docker.internal:5195/api/compliance/rates (kind)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/rates/8172185094919508552
  * Node Name: `http://host.docker.internal:5195/api/compliance/rates/8172185094919508552`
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
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/registers.xlsx%3Fyear=10&month=10&entity_id=
  * Node Name: `http://host.docker.internal:5195/api/compliance/registers.xlsx (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/settlements/10.xlsx
  * Node Name: `http://host.docker.internal:5195/api/compliance/settlements/10.xlsx`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/settlements/2734662082331994485
  * Node Name: `http://host.docker.internal:5195/api/compliance/settlements/2734662082331994485`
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
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/tds-return%3Ffy_start=10&quarter=10
  * Node Name: `http://host.docker.internal:5195/api/compliance/tds-return (fy_start,quarter)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `400`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/tds-return%3Ffy_start=http%253A%252F%252Fwww.google.com%252F&quarter=10
  * Node Name: `http://host.docker.internal:5195/api/compliance/tds-return (fy_start,quarter)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/tds-return.xlsx%3Ffy_start=10&quarter=10&note=
  * Node Name: `http://host.docker.internal:5195/api/compliance/tds-return.xlsx (fy_start,note,quarter)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `400`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/compliance/tds-return.xlsx%3Ffy_start=http%253A%252F%252Fwww.google.com%252F&quarter=10&note=
  * Node Name: `http://host.docker.internal:5195/api/compliance/tds-return.xlsx (fy_start,note,quarter)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/custom-fields%3Fentity=http%253A%252F%252Fwww.google.com%252F&include_inactive=false
  * Node Name: `http://host.docker.internal:5195/api/custom-fields (entity,include_inactive)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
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
* URL: http://host.docker.internal:5195/api/departments/10/6661081313923550094
  * Node Name: `http://host.docker.internal:5195/api/departments/10/6661081313923550094`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/departments/361330115682976165
  * Node Name: `http://host.docker.internal:5195/api/departments/361330115682976165`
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
* URL: http://host.docker.internal:5195/api/devices/5500103408881473792
  * Node Name: `http://host.docker.internal:5195/api/devices/5500103408881473792`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/cameras/10
  * Node Name: `http://host.docker.internal:5195/api/devices/cameras/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/cameras/10/4158832499493983966
  * Node Name: `http://host.docker.internal:5195/api/devices/cameras/10/4158832499493983966`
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
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/cameras/5354792323463140946
  * Node Name: `http://host.docker.internal:5195/api/devices/cameras/5354792323463140946`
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
* URL: http://host.docker.internal:5195/api/devices/unmatched%3Fstatus=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/devices/unmatched (status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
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
* URL: http://host.docker.internal:5195/api/devices/unmatched/10/446964183966650927
  * Node Name: `http://host.docker.internal:5195/api/devices/unmatched/10/446964183966650927`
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
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/devices/unmatched/3277537040660104266
  * Node Name: `http://host.docker.internal:5195/api/devices/unmatched/3277537040660104266`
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
* URL: http://host.docker.internal:5195/api/documents%3Fstatus=&employee_id=&document_type=
  * Node Name: `http://host.docker.internal:5195/api/documents (document_type,employee_id,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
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
* URL: http://host.docker.internal:5195/api/documents/10/8182812962595322931
  * Node Name: `http://host.docker.internal:5195/api/documents/10/8182812962595322931`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/documents/288705043571013421
  * Node Name: `http://host.docker.internal:5195/api/documents/288705043571013421`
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
* URL: http://host.docker.internal:5195/api/documents/download/6877025067654994215
  * Node Name: `http://host.docker.internal:5195/api/documents/download/6877025067654994215`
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
* URL: http://host.docker.internal:5195/api/documents/html/4397359068318717908
  * Node Name: `http://host.docker.internal:5195/api/documents/html/4397359068318717908`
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
* URL: http://host.docker.internal:5195/api/employees%3Finclude_inactive=false&page=&size=50&q=&department_id=&location_id=&status=
  * Node Name: `http://host.docker.internal:5195/api/employees (department_id,include_inactive,location_id,page,q,size,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/employees/10/4955229004827223022
  * Node Name: `http://host.docker.internal:5195/api/employees/10/4955229004827223022`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/employees/10/documents/7897376036170051224
  * Node Name: `http://host.docker.internal:5195/api/employees/10/documents/7897376036170051224`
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
* URL: http://host.docker.internal:5195/api/employees/10/documents/download/5243753119100326760
  * Node Name: `http://host.docker.internal:5195/api/employees/10/documents/download/5243753119100326760`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/employees/10/documents/download/filename
  * Node Name: `http://host.docker.internal:5195/api/employees/10/documents/download/filename`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/employees/6071480640013354703
  * Node Name: `http://host.docker.internal:5195/api/employees/6071480640013354703`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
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
  * Evidence: `422`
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
* URL: http://host.docker.internal:5195/api/exits/622107994732943219
  * Node Name: `http://host.docker.internal:5195/api/exits/622107994732943219`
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
* URL: http://host.docker.internal:5195/api/exits/interviews/4820178372637126062
  * Node Name: `http://host.docker.internal:5195/api/exits/interviews/4820178372637126062`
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
  * Evidence: `422`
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
* URL: http://host.docker.internal:5195/api/expenses/677383069133288290
  * Node Name: `http://host.docker.internal:5195/api/expenses/677383069133288290`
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
* URL: http://host.docker.internal:5195/api/expenses/claims/5909762112230536580
  * Node Name: `http://host.docker.internal:5195/api/expenses/claims/5909762112230536580`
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
* URL: http://host.docker.internal:5195/api/expenses/lines/10/3282696186466110468
  * Node Name: `http://host.docker.internal:5195/api/expenses/lines/10/3282696186466110468`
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
* URL: http://host.docker.internal:5195/api/expenses/lines/6164798671770358558
  * Node Name: `http://host.docker.internal:5195/api/expenses/lines/6164798671770358558`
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
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/expenses/report%3Fstart=start&end=end&by=category
  * Node Name: `http://host.docker.internal:5195/api/expenses/report (by,end,start)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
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
* URL: http://host.docker.internal:5195/api/expenses/travel/6343360808771768431
  * Node Name: `http://host.docker.internal:5195/api/expenses/travel/6343360808771768431`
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
* URL: http://host.docker.internal:5195/api/face/4805712894641048887
  * Node Name: `http://host.docker.internal:5195/api/face/4805712894641048887`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/face/cameras/3112393599907149378
  * Node Name: `http://host.docker.internal:5195/api/face/cameras/3112393599907149378`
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
* URL: http://host.docker.internal:5195/api/face/cameras/camera_id/6981511477692893131
  * Node Name: `http://host.docker.internal:5195/api/face/cameras/camera_id/6981511477692893131`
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
  * Evidence: `404`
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
* URL: http://host.docker.internal:5195/api/factory/2960581709694436072
  * Node Name: `http://host.docker.internal:5195/api/factory/2960581709694436072`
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
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feed%3Flimit=http%253A%252F%252Fwww.google.com%252F&cursor=&kind=
  * Node Name: `http://host.docker.internal:5195/api/feed (cursor,kind,limit)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/feed/4716909896730262530
  * Node Name: `http://host.docker.internal:5195/api/feed/4716909896730262530`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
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
* URL: http://host.docker.internal:5195/api/feed/me/2962418348902612820
  * Node Name: `http://host.docker.internal:5195/api/feed/me/2962418348902612820`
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
* URL: http://host.docker.internal:5195/api/feed/posts/10/4639485027053983417
  * Node Name: `http://host.docker.internal:5195/api/feed/posts/10/4639485027053983417`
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
* URL: http://host.docker.internal:5195/api/feed/posts/230351930973459948
  * Node Name: `http://host.docker.internal:5195/api/feed/posts/230351930973459948`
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
* URL: http://host.docker.internal:5195/api/feedback/8909391266260145879
  * Node Name: `http://host.docker.internal:5195/api/feedback/8909391266260145879`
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
* URL: http://host.docker.internal:5195/api/field/8978952855479179740
  * Node Name: `http://host.docker.internal:5195/api/field/8978952855479179740`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/alerts%3Fday=&employee_id=&kind=&unseen=false
  * Node Name: `http://host.docker.internal:5195/api/field/alerts (day,employee_id,kind,unseen)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/field/day%3Femployee_id=&day=
  * Node Name: `http://host.docker.internal:5195/api/field/day (day,employee_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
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
* URL: http://host.docker.internal:5195/api/field/places%3Fq=q&lat=&lng=&all=false
  * Node Name: `http://host.docker.internal:5195/api/field/places (all,lat,lng,q)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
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
* URL: http://host.docker.internal:5195/api/field/visits/10/4979202558455538382
  * Node Name: `http://host.docker.internal:5195/api/field/visits/10/4979202558455538382`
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
* URL: http://host.docker.internal:5195/api/field/visits/2350715004336251042
  * Node Name: `http://host.docker.internal:5195/api/field/visits/2350715004336251042`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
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
* URL: http://host.docker.internal:5195/api/gate/6255338555371991277
  * Node Name: `http://host.docker.internal:5195/api/gate/6255338555371991277`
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
* URL: http://host.docker.internal:5195/api/gate/inside%3Flocation_id=
  * Node Name: `http://host.docker.internal:5195/api/gate/inside (location_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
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
* URL: http://host.docker.internal:5195/api/gate/visitors/10/7066205044501861565
  * Node Name: `http://host.docker.internal:5195/api/gate/visitors/10/7066205044501861565`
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
* URL: http://host.docker.internal:5195/api/gate/visitors/918490105680950965
  * Node Name: `http://host.docker.internal:5195/api/gate/visitors/918490105680950965`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/goals%3Femployee_id=&category=&status=
  * Node Name: `http://host.docker.internal:5195/api/goals (category,employee_id,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/goals/828845521224273816
  * Node Name: `http://host.docker.internal:5195/api/goals/828845521224273816`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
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
* URL: http://host.docker.internal:5195/api/gulf/3240681319718245159
  * Node Name: `http://host.docker.internal:5195/api/gulf/3240681319718245159`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/bank-file%3Fentity_id=10&year=10&month=10&layout_id=&value_date=
  * Node Name: `http://host.docker.internal:5195/api/gulf/bank-file (entity_id,layout_id,month,value_date,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/bank-file-settings%3Fentity_id=10
  * Node Name: `http://host.docker.internal:5195/api/gulf/bank-file-settings (entity_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `400`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/bank-file-settings%3Fentity_id=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/gulf/bank-file-settings (entity_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/bank-salary.csv%3Fentity_id=10&year=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/gulf/bank-salary.csv (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `400`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/bank-salary.csv%3Fentity_id=http%253A%252F%252Fwww.google.com%252F&year=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/gulf/bank-salary.csv (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/contributions.xlsx%3Fentity_id=10&year=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/gulf/contributions.xlsx (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `400`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/contributions.xlsx%3Fentity_id=http%253A%252F%252Fwww.google.com%252F&year=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/gulf/contributions.xlsx (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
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
* URL: http://host.docker.internal:5195/api/gulf/employees/10/6316616742875840889
  * Node Name: `http://host.docker.internal:5195/api/gulf/employees/10/6316616742875840889`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/employees/1885985460451606260
  * Node Name: `http://host.docker.internal:5195/api/gulf/employees/1885985460451606260`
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
  * Evidence: `400`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/files%3Fyear=http%253A%252F%252Fwww.google.com%252F&month=10
  * Node Name: `http://host.docker.internal:5195/api/gulf/files (month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/gosi.xlsx%3Fentity_id=10&year=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/gulf/gosi.xlsx (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `400`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/gosi.xlsx%3Fentity_id=http%253A%252F%252Fwww.google.com%252F&year=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/gulf/gosi.xlsx (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/mudad.xlsx%3Fentity_id=10&year=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/gulf/mudad.xlsx (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `400`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/mudad.xlsx%3Fentity_id=http%253A%252F%252Fwww.google.com%252F&year=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/gulf/mudad.xlsx (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/oman-sif%3Fentity_id=10&year=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/gulf/oman-sif (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `400`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/oman-sif%3Fentity_id=http%253A%252F%252Fwww.google.com%252F&year=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/gulf/oman-sif (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/qatar-sif%3Fentity_id=10&year=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/gulf/qatar-sif (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `400`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/qatar-sif%3Fentity_id=http%253A%252F%252Fwww.google.com%252F&year=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/gulf/qatar-sif (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/wps-sif%3Fentity_id=10&year=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/gulf/wps-sif (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `400`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/gulf/wps-sif%3Fentity_id=http%253A%252F%252Fwww.google.com%252F&year=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/gulf/wps-sif (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/health/5213158835153479208
  * Node Name: `http://host.docker.internal:5195/api/health/5213158835153479208`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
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
* URL: http://host.docker.internal:5195/api/help/2093263555472922770
  * Node Name: `http://host.docker.internal:5195/api/help/2093263555472922770`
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
* URL: http://host.docker.internal:5195/api/help/admin/1990815819927280150
  * Node Name: `http://host.docker.internal:5195/api/help/admin/1990815819927280150`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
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
* URL: http://host.docker.internal:5195/api/help/articles/675557013356622492
  * Node Name: `http://host.docker.internal:5195/api/help/articles/675557013356622492`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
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
* URL: http://host.docker.internal:5195/api/help/files/10/326891376716016944
  * Node Name: `http://host.docker.internal:5195/api/help/files/10/326891376716016944`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/files/8629523606067341410
  * Node Name: `http://host.docker.internal:5195/api/help/files/8629523606067341410`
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
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/tickets%3Fscope=mine&status=&category_id=&assigned=any&breaching=false
  * Node Name: `http://host.docker.internal:5195/api/help/tickets (assigned,breaching,category_id,scope,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/help/tickets/8608006168934281595
  * Node Name: `http://host.docker.internal:5195/api/help/tickets/8608006168934281595`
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
* URL: http://host.docker.internal:5195/api/hiring/8118431070903620642
  * Node Name: `http://host.docker.internal:5195/api/hiring/8118431070903620642`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/hiring/seal%3Fentity_id=
  * Node Name: `http://host.docker.internal:5195/api/hiring/seal (entity_id)`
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
* URL: http://host.docker.internal:5195/api/hr-access-roles/10
  * Node Name: `http://host.docker.internal:5195/api/hr-access-roles/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/hr-access-roles/1461641329192627392
  * Node Name: `http://host.docker.internal:5195/api/hr-access-roles/1461641329192627392`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/hr-policies%3Fcategory=&search=ZAP&active_only=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/hr-policies (active_only,category,search)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/iclock/
  * Node Name: `http://host.docker.internal:5195/api/iclock/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/iclock/4388954878482995438
  * Node Name: `http://host.docker.internal:5195/api/iclock/4388954878482995438`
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
* URL: http://host.docker.internal:5195/api/imports/7766129322612790832
  * Node Name: `http://host.docker.internal:5195/api/imports/7766129322612790832`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/imports/batches/10/966648884124504752
  * Node Name: `http://host.docker.internal:5195/api/imports/batches/10/966648884124504752`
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
  * Evidence: `410`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/imports/batches/3087763153880904555
  * Node Name: `http://host.docker.internal:5195/api/imports/batches/3087763153880904555`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/imports/kind
  * Node Name: `http://host.docker.internal:5195/api/imports/kind`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/imports/kind/5578724521223802217
  * Node Name: `http://host.docker.internal:5195/api/imports/kind/5578724521223802217`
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
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/inbox/8440207739272022637
  * Node Name: `http://host.docker.internal:5195/api/inbox/8440207739272022637`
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
* URL: http://host.docker.internal:5195/api/integrations/8665675658860162148
  * Node Name: `http://host.docker.internal:5195/api/integrations/8665675658860162148`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/4365226810110308161
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/4365226810110308161`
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
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/claims%3Fentity_id=10&year=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/claims (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/claims%3Fentity_id=http%253A%252F%252Fwww.google.com%252F&year=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/claims (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/map
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/map`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/10/runs
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/10/runs`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/apps/5449058296457766195
  * Node Name: `http://host.docker.internal:5195/api/integrations/apps/5449058296457766195`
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
  * Evidence: `400`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/journal%3Fentity_id=http%253A%252F%252Fwww.google.com%252F&year=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/integrations/journal (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/journal.csv%3Fentity_id=10&year=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/integrations/journal.csv (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `400`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/journal.csv%3Fentity_id=http%253A%252F%252Fwww.google.com%252F&year=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/integrations/journal.csv (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/journal.xml%3Fentity_id=10&year=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/integrations/journal.xml (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `400`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/journal.xml%3Fentity_id=http%253A%252F%252Fwww.google.com%252F&year=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/integrations/journal.xml (entity_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/webhooks/10
  * Node Name: `http://host.docker.internal:5195/api/integrations/webhooks/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/webhooks/10/6737785352599322974
  * Node Name: `http://host.docker.internal:5195/api/integrations/webhooks/10/6737785352599322974`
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
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/integrations/webhooks/5216995178506107670
  * Node Name: `http://host.docker.internal:5195/api/integrations/webhooks/5216995178506107670`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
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
* URL: http://host.docker.internal:5195/api/internships/7228592905615556576
  * Node Name: `http://host.docker.internal:5195/api/internships/7228592905615556576`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/internships/rules
  * Node Name: `http://host.docker.internal:5195/api/internships/rules`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/internships/rules/8541755335017131092
  * Node Name: `http://host.docker.internal:5195/api/internships/rules/8541755335017131092`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/job-changes%3Fstatus=pending&employee_id=
  * Node Name: `http://host.docker.internal:5195/api/job-changes (employee_id,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/job-changes/826168437643077948
  * Node Name: `http://host.docker.internal:5195/api/job-changes/826168437643077948`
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
* URL: http://host.docker.internal:5195/api/job-changes/employee/2715542963168894689
  * Node Name: `http://host.docker.internal:5195/api/job-changes/employee/2715542963168894689`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys%3Fkind=&status=active&employee_id=&q=
  * Node Name: `http://host.docker.internal:5195/api/journeys (employee_id,kind,q,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys/2688778617763047330
  * Node Name: `http://host.docker.internal:5195/api/journeys/2688778617763047330`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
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
* URL: http://host.docker.internal:5195/api/journeys/tasks/10/1013911007940838299
  * Node Name: `http://host.docker.internal:5195/api/journeys/tasks/10/1013911007940838299`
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
* URL: http://host.docker.internal:5195/api/journeys/tasks/8675378881080805531
  * Node Name: `http://host.docker.internal:5195/api/journeys/tasks/8675378881080805531`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys/templates/10
  * Node Name: `http://host.docker.internal:5195/api/journeys/templates/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys/templates/10/9185117725379892275
  * Node Name: `http://host.docker.internal:5195/api/journeys/templates/10/9185117725379892275`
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
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/journeys/templates/5620322160506486250
  * Node Name: `http://host.docker.internal:5195/api/journeys/templates/5620322160506486250`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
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
* URL: http://host.docker.internal:5195/api/kiosk/7992204683142107720
  * Node Name: `http://host.docker.internal:5195/api/kiosk/7992204683142107720`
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
* URL: http://host.docker.internal:5195/api/learning/3316745103652524004
  * Node Name: `http://host.docker.internal:5195/api/learning/3316745103652524004`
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
* URL: http://host.docker.internal:5195/api/learning/admin/1961935835210383767
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/1961935835210383767`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/assignments%3Fcourse_id=&status=&location_id=&q=
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/assignments (course_id,location_id,q,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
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
* URL: http://host.docker.internal:5195/api/learning/admin/courses/10
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/courses/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/courses/5243261862454033070
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/courses/5243261862454033070`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/admin/report/32200200520773180
  * Node Name: `http://host.docker.internal:5195/api/learning/admin/report/32200200520773180`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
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
* URL: http://host.docker.internal:5195/api/learning/assignments/10/3848060628026330982
  * Node Name: `http://host.docker.internal:5195/api/learning/assignments/10/3848060628026330982`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/assignments/8115502085917881494
  * Node Name: `http://host.docker.internal:5195/api/learning/assignments/8115502085917881494`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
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
* URL: http://host.docker.internal:5195/api/learning/items/10/5087042192344959662
  * Node Name: `http://host.docker.internal:5195/api/learning/items/10/5087042192344959662`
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
* URL: http://host.docker.internal:5195/api/learning/items/2257481381081609215
  * Node Name: `http://host.docker.internal:5195/api/learning/items/2257481381081609215`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/learning/me/1711302207056738832
  * Node Name: `http://host.docker.internal:5195/api/learning/me/1711302207056738832`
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
* URL: http://host.docker.internal:5195/api/learning/sessions/10/5716777120674144398
  * Node Name: `http://host.docker.internal:5195/api/learning/sessions/10/5716777120674144398`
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
* URL: http://host.docker.internal:5195/api/learning/sessions/5127486785862411183
  * Node Name: `http://host.docker.internal:5195/api/learning/sessions/5127486785862411183`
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
* URL: http://host.docker.internal:5195/api/leaves/6838211713195900129
  * Node Name: `http://host.docker.internal:5195/api/leaves/6838211713195900129`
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
* URL: http://host.docker.internal:5195/api/leaves/balance/7107405295915390984
  * Node Name: `http://host.docker.internal:5195/api/leaves/balance/7107405295915390984`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/leaves/comp-off/3075724750184161474
  * Node Name: `http://host.docker.internal:5195/api/leaves/comp-off/3075724750184161474`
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
* URL: http://host.docker.internal:5195/api/leaves/history/3884667673052395408
  * Node Name: `http://host.docker.internal:5195/api/leaves/history/3884667673052395408`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/locations/7489639733101981554
  * Node Name: `http://host.docker.internal:5195/api/locations/7489639733101981554`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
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
* URL: http://host.docker.internal:5195/api/manpower/3137634925791801442
  * Node Name: `http://host.docker.internal:5195/api/manpower/3137634925791801442`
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
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/manpower/plans%3Fentity_id=&fy_start=
  * Node Name: `http://host.docker.internal:5195/api/manpower/plans (entity_id,fy_start)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/manpower/plans/10
  * Node Name: `http://host.docker.internal:5195/api/manpower/plans/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/manpower/plans/10/3932507601611533486
  * Node Name: `http://host.docker.internal:5195/api/manpower/plans/10/3932507601611533486`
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
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/manpower/plans/10/vs-actual%3Fas_of=&by=line
  * Node Name: `http://host.docker.internal:5195/api/manpower/plans/10/vs-actual (as_of,by)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/manpower/plans/5749023218283600265
  * Node Name: `http://host.docker.internal:5195/api/manpower/plans/5749023218283600265`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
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
* URL: http://host.docker.internal:5195/api/messaging/6326065250804186921
  * Node Name: `http://host.docker.internal:5195/api/messaging/6326065250804186921`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/messaging/log%3Fstatus=&event=&candidate_id=
  * Node Name: `http://host.docker.internal:5195/api/messaging/log (candidate_id,event,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/messaging/self-service/3934185199052530780
  * Node Name: `http://host.docker.internal:5195/api/messaging/self-service/3934185199052530780`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/messaging/self-service/conversations%3Flimit=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/messaging/self-service/conversations (limit)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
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
* URL: http://host.docker.internal:5195/api/messaging/whatsapp/4600569577849331419
  * Node Name: `http://host.docker.internal:5195/api/messaging/whatsapp/4600569577849331419`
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
* URL: http://host.docker.internal:5195/api/messaging/whatsapp/file/8708516996394308668
  * Node Name: `http://host.docker.internal:5195/api/messaging/whatsapp/file/8708516996394308668`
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
* URL: http://host.docker.internal:5195/api/notifications/59513681347541623
  * Node Name: `http://host.docker.internal:5195/api/notifications/59513681347541623`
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
* URL: http://host.docker.internal:5195/api/notifications/me/8640285759551341919
  * Node Name: `http://host.docker.internal:5195/api/notifications/me/8640285759551341919`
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
* URL: http://host.docker.internal:5195/api/oauth/6837934493764195078
  * Node Name: `http://host.docker.internal:5195/api/oauth/6837934493764195078`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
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
* URL: http://host.docker.internal:5195/api/oauth/requests/8406838235070616247
  * Node Name: `http://host.docker.internal:5195/api/oauth/requests/8406838235070616247`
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
* URL: http://host.docker.internal:5195/api/offers/10/7546738710545328251
  * Node Name: `http://host.docker.internal:5195/api/offers/10/7546738710545328251`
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
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/offers/4844843460435181279
  * Node Name: `http://host.docker.internal:5195/api/offers/4844843460435181279`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/okrs/1191563589274164636
  * Node Name: `http://host.docker.internal:5195/api/okrs/1191563589274164636`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/one-on-ones/10
  * Node Name: `http://host.docker.internal:5195/api/one-on-ones/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/one-on-ones/1028529432068785
  * Node Name: `http://host.docker.internal:5195/api/one-on-ones/1028529432068785`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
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
* URL: http://host.docker.internal:5195/api/org/6252619245932161315
  * Node Name: `http://host.docker.internal:5195/api/org/6252619245932161315`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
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
* URL: http://host.docker.internal:5195/api/org/employees/10/545286987500811807
  * Node Name: `http://host.docker.internal:5195/api/org/employees/10/545286987500811807`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/org/employees/1640620757114167330
  * Node Name: `http://host.docker.internal:5195/api/org/employees/1640620757114167330`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/org/expiring%3Fdays=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/org/expiring (days)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/overtime%3Fscope=mine&status=all&start=&end=
  * Node Name: `http://host.docker.internal:5195/api/overtime (end,scope,start,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/pay-grades%3Finclude_inactive=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/pay-grades (include_inactive)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/pay-revisions/10
  * Node Name: `http://host.docker.internal:5195/api/pay-revisions/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/pay-revisions/10/266430629253557973
  * Node Name: `http://host.docker.internal:5195/api/pay-revisions/10/266430629253557973`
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
* URL: http://host.docker.internal:5195/api/pay-revisions/4506796325498313904
  * Node Name: `http://host.docker.internal:5195/api/pay-revisions/4506796325498313904`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees%3Factive=
  * Node Name: `http://host.docker.internal:5195/api/payees (active)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/301695544888280854
  * Node Name: `http://host.docker.internal:5195/api/payees/301695544888280854`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/bills%3Fstatus=&payee_id=
  * Node Name: `http://host.docker.internal:5195/api/payees/bills (payee_id,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/bills/10
  * Node Name: `http://host.docker.internal:5195/api/payees/bills/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/bills/10/642807453261125324
  * Node Name: `http://host.docker.internal:5195/api/payees/bills/10/642807453261125324`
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
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/bills/4644271099058388770
  * Node Name: `http://host.docker.internal:5195/api/payees/bills/4644271099058388770`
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
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/tds-certificates
  * Node Name: `http://host.docker.internal:5195/api/payees/tds-certificates`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/tds-certificates%3Ftax_year=10&quarter=10
  * Node Name: `http://host.docker.internal:5195/api/payees/tds-certificates (quarter,tax_year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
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
* URL: http://host.docker.internal:5195/api/payees/tds-certificates/10/6830071443387763563
  * Node Name: `http://host.docker.internal:5195/api/payees/tds-certificates/10/6830071443387763563`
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
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/tds-certificates/6876025597424288539
  * Node Name: `http://host.docker.internal:5195/api/payees/tds-certificates/6876025597424288539`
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
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payees/tds-rates%3Ftax_year=
  * Node Name: `http://host.docker.internal:5195/api/payees/tds-rates (tax_year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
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
* URL: http://host.docker.internal:5195/api/payouts/7565409709697417509
  * Node Name: `http://host.docker.internal:5195/api/payouts/7565409709697417509`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/accounts%3Fentity_id=
  * Node Name: `http://host.docker.internal:5195/api/payouts/accounts (entity_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/batches/10/3978647345530922635
  * Node Name: `http://host.docker.internal:5195/api/payouts/batches/10/3978647345530922635`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payouts/batches/1110684311804940044
  * Node Name: `http://host.docker.internal:5195/api/payouts/batches/1110684311804940044`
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
  * Evidence: `422`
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
* URL: http://host.docker.internal:5195/api/payroll/holds%3Factive=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/payroll/holds (active)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/holds/6762424338009232810
  * Node Name: `http://host.docker.internal:5195/api/payroll/holds/6762424338009232810`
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
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/inputs
  * Node Name: `http://host.docker.internal:5195/api/payroll/inputs`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/inputs%3Fyear=10&month=10&entity_id=&location_id=
  * Node Name: `http://host.docker.internal:5195/api/payroll/inputs (entity_id,location_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/inputs/8428551517416045756
  * Node Name: `http://host.docker.internal:5195/api/payroll/inputs/8428551517416045756`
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
* URL: http://host.docker.internal:5195/api/payroll/inputs/employee/10%3Fyear=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/payroll/inputs/employee/10 (month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/inputs/employee/8551828374770588835
  * Node Name: `http://host.docker.internal:5195/api/payroll/inputs/employee/8551828374770588835`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/inputs/register.xlsx%3Fyear=10&month=10
  * Node Name: `http://host.docker.internal:5195/api/payroll/inputs/register.xlsx (month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/inputs/sheet.xlsx%3Fyear=10&month=10&entity_id=&location_id=
  * Node Name: `http://host.docker.internal:5195/api/payroll/inputs/sheet.xlsx (entity_id,location_id,month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/off-cycle%3Fyear=
  * Node Name: `http://host.docker.internal:5195/api/payroll/off-cycle (year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/off-cycle/10
  * Node Name: `http://host.docker.internal:5195/api/payroll/off-cycle/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/off-cycle/10.xlsx
  * Node Name: `http://host.docker.internal:5195/api/payroll/off-cycle/10.xlsx`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/off-cycle/10/5142304770163103902
  * Node Name: `http://host.docker.internal:5195/api/payroll/off-cycle/10/5142304770163103902`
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
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/off-cycle/1459038413374122851
  * Node Name: `http://host.docker.internal:5195/api/payroll/off-cycle/1459038413374122851`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/record
  * Node Name: `http://host.docker.internal:5195/api/payroll/record`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/record/10/3827945292514452414
  * Node Name: `http://host.docker.internal:5195/api/payroll/record/10/3827945292514452414`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/record/10/payslip.pdf%3Flang=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/payroll/record/10/payslip.pdf (lang)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/record/4447579285833831366
  * Node Name: `http://host.docker.internal:5195/api/payroll/record/4447579285833831366`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/runs/10
  * Node Name: `http://host.docker.internal:5195/api/payroll/runs/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/runs/10.xlsx
  * Node Name: `http://host.docker.internal:5195/api/payroll/runs/10.xlsx`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/runs/10/750114845412096601
  * Node Name: `http://host.docker.internal:5195/api/payroll/runs/10/750114845412096601`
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
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/payroll/runs/7507366716869029328
  * Node Name: `http://host.docker.internal:5195/api/payroll/runs/7507366716869029328`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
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
* URL: http://host.docker.internal:5195/api/performance/2170999198604765123
  * Node Name: `http://host.docker.internal:5195/api/performance/2170999198604765123`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/cycles/10
  * Node Name: `http://host.docker.internal:5195/api/performance/cycles/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/cycles/10/3347129948496914643
  * Node Name: `http://host.docker.internal:5195/api/performance/cycles/10/3347129948496914643`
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
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/cycles/10/export
  * Node Name: `http://host.docker.internal:5195/api/performance/cycles/10/export`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/cycles/10/preview
  * Node Name: `http://host.docker.internal:5195/api/performance/cycles/10/preview`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/cycles/6210920226064251
  * Node Name: `http://host.docker.internal:5195/api/performance/cycles/6210920226064251`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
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
* URL: http://host.docker.internal:5195/api/performance/employees/10/6514001472989550242
  * Node Name: `http://host.docker.internal:5195/api/performance/employees/10/6514001472989550242`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/employees/2461816339392586857
  * Node Name: `http://host.docker.internal:5195/api/performance/employees/2461816339392586857`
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
* URL: http://host.docker.internal:5195/api/performance/forms/5052273035905278767
  * Node Name: `http://host.docker.internal:5195/api/performance/forms/5052273035905278767`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/pips/10
  * Node Name: `http://host.docker.internal:5195/api/performance/pips/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/performance/pips/5013676430987283114
  * Node Name: `http://host.docker.internal:5195/api/performance/pips/5013676430987283114`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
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
* URL: http://host.docker.internal:5195/api/preboarding/6152895853714259554
  * Node Name: `http://host.docker.internal:5195/api/preboarding/6152895853714259554`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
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
* URL: http://host.docker.internal:5195/api/privacy/7782877271208672771
  * Node Name: `http://host.docker.internal:5195/api/privacy/7782877271208672771`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/breaches/10
  * Node Name: `http://host.docker.internal:5195/api/privacy/breaches/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/breaches/8470788409775535736
  * Node Name: `http://host.docker.internal:5195/api/privacy/breaches/8470788409775535736`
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
* URL: http://host.docker.internal:5195/api/privacy/me/8911025389063218413
  * Node Name: `http://host.docker.internal:5195/api/privacy/me/8911025389063218413`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/notices/4652436492836512818
  * Node Name: `http://host.docker.internal:5195/api/privacy/notices/4652436492836512818`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/retention/405019683171456989
  * Node Name: `http://host.docker.internal:5195/api/privacy/retention/405019683171456989`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/privacy/retention/preview%3Fdays=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/privacy/retention/preview (days)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/probation%3Fview=http%253A%252F%252Fwww.google.com%252F&days=30
  * Node Name: `http://host.docker.internal:5195/api/probation (days,view)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/probation/4437463805952105221
  * Node Name: `http://host.docker.internal:5195/api/probation/4437463805952105221`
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
* URL: http://host.docker.internal:5195/api/probation/employees/4757320914192730483
  * Node Name: `http://host.docker.internal:5195/api/probation/employees/4757320914192730483`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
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
* URL: http://host.docker.internal:5195/api/probation/reviews/8791714485417805642
  * Node Name: `http://host.docker.internal:5195/api/probation/reviews/8791714485417805642`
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
* URL: http://host.docker.internal:5195/api/profile/4407274263816862058
  * Node Name: `http://host.docker.internal:5195/api/profile/4407274263816862058`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/profile/requests/10
  * Node Name: `http://host.docker.internal:5195/api/profile/requests/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/profile/requests/10/9158493851091333480
  * Node Name: `http://host.docker.internal:5195/api/profile/requests/10/9158493851091333480`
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
* URL: http://host.docker.internal:5195/api/profile/requests/4818302853922368633
  * Node Name: `http://host.docker.internal:5195/api/profile/requests/4818302853922368633`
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
* URL: http://host.docker.internal:5195/api/public/4086585764235444102
  * Node Name: `http://host.docker.internal:5195/api/public/4086585764235444102`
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
* URL: http://host.docker.internal:5195/api/public/app/851849679384693902
  * Node Name: `http://host.docker.internal:5195/api/public/app/851849679384693902`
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
* URL: http://host.docker.internal:5195/api/public/apps/3393974553023791732
  * Node Name: `http://host.docker.internal:5195/api/public/apps/3393974553023791732`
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
* URL: http://host.docker.internal:5195/api/public/calendar/1804760269976693490
  * Node Name: `http://host.docker.internal:5195/api/public/calendar/1804760269976693490`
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
* URL: http://host.docker.internal:5195/api/public/careers/10/4985463046622847627
  * Node Name: `http://host.docker.internal:5195/api/public/careers/10/4985463046622847627`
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
* URL: http://host.docker.internal:5195/api/public/careers/10/jobs/8428079435527110458
  * Node Name: `http://host.docker.internal:5195/api/public/careers/10/jobs/8428079435527110458`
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
* URL: http://host.docker.internal:5195/api/public/careers/10/sitemap.xml
  * Node Name: `http://host.docker.internal:5195/api/public/careers/10/sitemap.xml`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/careers/5991318901311119679
  * Node Name: `http://host.docker.internal:5195/api/public/careers/5991318901311119679`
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
* URL: http://host.docker.internal:5195/api/public/careers/chat/7264473416570718877
  * Node Name: `http://host.docker.internal:5195/api/public/careers/chat/7264473416570718877`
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
* URL: http://host.docker.internal:5195/api/public/careers/link/477553054093899644
  * Node Name: `http://host.docker.internal:5195/api/public/careers/link/477553054093899644`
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
* URL: http://host.docker.internal:5195/api/public/hiring/10/2582425276581489234
  * Node Name: `http://host.docker.internal:5195/api/public/hiring/10/2582425276581489234`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/hiring/3145646004908483434
  * Node Name: `http://host.docker.internal:5195/api/public/hiring/3145646004908483434`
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
* URL: http://host.docker.internal:5195/api/public/hiring/agency/563490939050845951
  * Node Name: `http://host.docker.internal:5195/api/public/hiring/agency/563490939050845951`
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
* URL: http://host.docker.internal:5195/api/public/interview/7314479437224322080
  * Node Name: `http://host.docker.internal:5195/api/public/interview/7314479437224322080`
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
* URL: http://host.docker.internal:5195/api/public/interview/book/7440927291642711618
  * Node Name: `http://host.docker.internal:5195/api/public/interview/book/7440927291642711618`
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
* URL: http://host.docker.internal:5195/api/public/interview/token/7826787319553402360
  * Node Name: `http://host.docker.internal:5195/api/public/interview/token/7826787319553402360`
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
* URL: http://host.docker.internal:5195/api/public/interview/token/code/5056245166936338884
  * Node Name: `http://host.docker.internal:5195/api/public/interview/token/code/5056245166936338884`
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
* URL: http://host.docker.internal:5195/api/public/join/2529383715693419947
  * Node Name: `http://host.docker.internal:5195/api/public/join/2529383715693419947`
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
* URL: http://host.docker.internal:5195/api/public/join/token/319036181440661639
  * Node Name: `http://host.docker.internal:5195/api/public/join/token/319036181440661639`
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
* URL: http://host.docker.internal:5195/api/public/join/token/appointment/1472093937973558819
  * Node Name: `http://host.docker.internal:5195/api/public/join/token/appointment/1472093937973558819`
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
* URL: http://host.docker.internal:5195/api/public/join/token/appointment/pages/654523050114198404
  * Node Name: `http://host.docker.internal:5195/api/public/join/token/appointment/pages/654523050114198404`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/public/join/token/form
  * Node Name: `http://host.docker.internal:5195/api/public/join/token/form`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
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
* URL: http://host.docker.internal:5195/api/public/learning/2381154381374427984
  * Node Name: `http://host.docker.internal:5195/api/public/learning/2381154381374427984`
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
* URL: http://host.docker.internal:5195/api/public/learning/certificates/number%3Fk=https%253A%252F%252F4711031957260843550%25252eowasp%25252eorg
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
* URL: http://host.docker.internal:5195/api/public/offer/3050173459690693486
  * Node Name: `http://host.docker.internal:5195/api/public/offer/3050173459690693486`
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
* URL: http://host.docker.internal:5195/api/public/offer/token/4110298244641143470
  * Node Name: `http://host.docker.internal:5195/api/public/offer/token/4110298244641143470`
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
* URL: http://host.docker.internal:5195/api/public/offer/token/letter/4129323092178292418
  * Node Name: `http://host.docker.internal:5195/api/public/offer/token/letter/4129323092178292418`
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
* URL: http://host.docker.internal:5195/api/public/offer/token/letter/pages/8337406293284430605
  * Node Name: `http://host.docker.internal:5195/api/public/offer/token/letter/pages/8337406293284430605`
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
* URL: http://host.docker.internal:5195/api/public/payee-certificates/8286427559332563156
  * Node Name: `http://host.docker.internal:5195/api/public/payee-certificates/8286427559332563156`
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
* URL: http://host.docker.internal:5195/api/public/sign/3852285659793813261
  * Node Name: `http://host.docker.internal:5195/api/public/sign/3852285659793813261`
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
* URL: http://host.docker.internal:5195/api/public/sign/token/6620427766798462817
  * Node Name: `http://host.docker.internal:5195/api/public/sign/token/6620427766798462817`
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
* URL: http://host.docker.internal:5195/api/public/sign/token/pages/1729177893807601057
  * Node Name: `http://host.docker.internal:5195/api/public/sign/token/pages/1729177893807601057`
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
* URL: http://host.docker.internal:5195/api/push/4172718306405613224
  * Node Name: `http://host.docker.internal:5195/api/push/4172718306405613224`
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
* URL: http://host.docker.internal:5195/api/recruit/250993857417841390
  * Node Name: `http://host.docker.internal:5195/api/recruit/250993857417841390`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/applicants%3Fq=&stage=&vacancy_id=&source=&pool=&limit=200&offset=0
  * Node Name: `http://host.docker.internal:5195/api/recruit/applicants (limit,offset,pool,q,source,stage,vacancy_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/applicants/10/3194791701402198108
  * Node Name: `http://host.docker.internal:5195/api/recruit/applicants/10/3194791701402198108`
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
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/applicants/10/files/4731656601004181859
  * Node Name: `http://host.docker.internal:5195/api/recruit/applicants/10/files/4731656601004181859`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/applicants/8081570064457808521
  * Node Name: `http://host.docker.internal:5195/api/recruit/applicants/8081570064457808521`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/applications
  * Node Name: `http://host.docker.internal:5195/api/recruit/applications`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/applications/6352396782924886550
  * Node Name: `http://host.docker.internal:5195/api/recruit/applications/6352396782924886550`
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
* URL: http://host.docker.internal:5195/api/recruit/channels/6088719279773069498
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/6088719279773069498`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/accounts%3Fentity_id=
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/accounts (entity_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/mail%3Fstatus=&limit=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/mail (limit,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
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
* URL: http://host.docker.internal:5195/api/recruit/channels/posts/10/2452028887199979082
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/posts/10/2452028887199979082`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/posts/4067114279572540066
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/posts/4067114279572540066`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/referrals%3Fstatus=&vacancy_id=
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/referrals (status,vacancy_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/referrals/2640494589551420474
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/referrals/2640494589551420474`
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
* URL: http://host.docker.internal:5195/api/recruit/channels/vacancies/10/7482121555733583202
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/vacancies/10/7482121555733583202`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/channels/vacancies/6757959996861212500
  * Node Name: `http://host.docker.internal:5195/api/recruit/channels/vacancies/6757959996861212500`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/conversations%3Fq=&needs_hr=&visitors=false&limit=100
  * Node Name: `http://host.docker.internal:5195/api/recruit/conversations (limit,needs_hr,q,visitors)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/conversations/5184176515035803053
  * Node Name: `http://host.docker.internal:5195/api/recruit/conversations/5184176515035803053`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/conversations/sessions
  * Node Name: `http://host.docker.internal:5195/api/recruit/conversations/sessions`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/conversations/sessions/10
  * Node Name: `http://host.docker.internal:5195/api/recruit/conversations/sessions/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/conversations/sessions/8284699319952832986
  * Node Name: `http://host.docker.internal:5195/api/recruit/conversations/sessions/8284699319952832986`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews%3Ffrom=&to=&mine=false&vacancy_id=&application_id=&status=
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews (application_id,from,mine,status,to,vacancy_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/10/5536282100873903082
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/10/5536282100873903082`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/1566488478603655592
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/1566488478603655592`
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
* URL: http://host.docker.internal:5195/api/recruit/interviews/applications/10/5543980737535537205
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/applications/10/5543980737535537205`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/applications/8987465763904451070
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/applications/8987465763904451070`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/drives%3Fstatus=&from=
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/drives (from,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/drives/10
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/drives/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/drives/10/8818826943721557088
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/drives/10/8818826943721557088`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/drives/7155327185277955304
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/drives/7155327185277955304`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/interviews/slots%3Fvacancy_id=&round_no=&from=&to=&open_only=false
  * Node Name: `http://host.docker.internal:5195/api/recruit/interviews/slots (from,open_only,round_no,to,vacancy_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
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
* URL: http://host.docker.internal:5195/api/recruit/reports/250804424488738073
  * Node Name: `http://host.docker.internal:5195/api/recruit/reports/250804424488738073`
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
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/reports/funnel%3Fvacancy_id=&entity_id=&from=&to=&format=json
  * Node Name: `http://host.docker.internal:5195/api/recruit/reports/funnel (entity_id,format,from,to,vacancy_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/reports/interviewers%3Fvacancy_id=&entity_id=&from=&to=&format=json
  * Node Name: `http://host.docker.internal:5195/api/recruit/reports/interviewers (entity_id,format,from,to,vacancy_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/reports/offers%3Fvacancy_id=&entity_id=&from=&to=&format=json
  * Node Name: `http://host.docker.internal:5195/api/recruit/reports/offers (entity_id,format,from,to,vacancy_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/reports/sources%3Fvacancy_id=&entity_id=&from=&to=&format=json
  * Node Name: `http://host.docker.internal:5195/api/recruit/reports/sources (entity_id,format,from,to,vacancy_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/reports/time-to-hire%3Fvacancy_id=&entity_id=&from=&to=&format=json
  * Node Name: `http://host.docker.internal:5195/api/recruit/reports/time-to-hire (entity_id,format,from,to,vacancy_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/requisitions%3Fstatus=http%253A%252F%252Fwww.google.com%252F&mine=false
  * Node Name: `http://host.docker.internal:5195/api/recruit/requisitions (mine,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/requisitions/9002694857523858651
  * Node Name: `http://host.docker.internal:5195/api/recruit/requisitions/9002694857523858651`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/templates%3Factive=&designation=
  * Node Name: `http://host.docker.internal:5195/api/recruit/templates (active,designation)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/vacancies%3Fstatus=&q=&location_id=
  * Node Name: `http://host.docker.internal:5195/api/recruit/vacancies (location_id,q,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/vacancies/10/4389768821986604328
  * Node Name: `http://host.docker.internal:5195/api/recruit/vacancies/10/4389768821986604328`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/recruit/vacancies/5063907981249898002
  * Node Name: `http://host.docker.internal:5195/api/recruit/vacancies/5063907981249898002`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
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
* URL: http://host.docker.internal:5195/api/report-builder/8320602022427592989
  * Node Name: `http://host.docker.internal:5195/api/report-builder/8320602022427592989`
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
* URL: http://host.docker.internal:5195/api/report-builder/builtin/296515792078960868
  * Node Name: `http://host.docker.internal:5195/api/report-builder/builtin/296515792078960868`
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
* URL: http://host.docker.internal:5195/api/report-builder/builtin/key/7237333876961845687
  * Node Name: `http://host.docker.internal:5195/api/report-builder/builtin/key/7237333876961845687`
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
* URL: http://host.docker.internal:5195/api/report-builder/reports/10
  * Node Name: `http://host.docker.internal:5195/api/report-builder/reports/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/report-builder/reports/5908377636394059154
  * Node Name: `http://host.docker.internal:5195/api/report-builder/reports/5908377636394059154`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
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
* URL: http://host.docker.internal:5195/api/report-builder/runs/10/2725878047419599122
  * Node Name: `http://host.docker.internal:5195/api/report-builder/runs/10/2725878047419599122`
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
* URL: http://host.docker.internal:5195/api/report-builder/runs/453098398723662645
  * Node Name: `http://host.docker.internal:5195/api/report-builder/runs/453098398723662645`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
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
* URL: http://host.docker.internal:5195/api/reports/6138801218751742277
  * Node Name: `http://host.docker.internal:5195/api/reports/6138801218751742277`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/reports/runs%3Flimit=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/reports/runs (limit)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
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
* URL: http://host.docker.internal:5195/api/reports/runs/10/5919488617341709404
  * Node Name: `http://host.docker.internal:5195/api/reports/runs/10/5919488617341709404`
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
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/reports/runs/2639607804298727813
  * Node Name: `http://host.docker.internal:5195/api/reports/runs/2639607804298727813`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/reports/timesheet.xlsx%3Fstart=start&end=end&scope=all&scope_id=&scope_value=
  * Node Name: `http://host.docker.internal:5195/api/reports/timesheet.xlsx (end,scope,scope_id,scope_value,start)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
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
* URL: http://host.docker.internal:5195/api/salary/8082012115969215082
  * Node Name: `http://host.docker.internal:5195/api/salary/8082012115969215082`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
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
* URL: http://host.docker.internal:5195/api/salary/employees/8055574239873243580
  * Node Name: `http://host.docker.internal:5195/api/salary/employees/8055574239873243580`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/salary/structures%3Finclude_inactive=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/salary/structures (include_inactive)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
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
* URL: http://host.docker.internal:5195/api/scim/7079651855133861034
  * Node Name: `http://host.docker.internal:5195/api/scim/7079651855133861034`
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
* URL: http://host.docker.internal:5195/api/scim/v2/4397426664623907433
  * Node Name: `http://host.docker.internal:5195/api/scim/v2/4397426664623907433`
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
* URL: http://host.docker.internal:5195/api/scim/v2/ResourceTypes/501419738933367065
  * Node Name: `http://host.docker.internal:5195/api/scim/v2/ResourceTypes/501419738933367065`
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
* URL: http://host.docker.internal:5195/api/scim/v2/Schemas/6221606111591437835
  * Node Name: `http://host.docker.internal:5195/api/scim/v2/Schemas/6221606111591437835`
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
* URL: http://host.docker.internal:5195/api/scim/v2/Users/1798065172442796571
  * Node Name: `http://host.docker.internal:5195/api/scim/v2/Users/1798065172442796571`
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
* URL: http://host.docker.internal:5195/api/security-controls/4363885386471991097
  * Node Name: `http://host.docker.internal:5195/api/security-controls/4363885386471991097`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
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
* URL: http://host.docker.internal:5195/api/security-controls/registers/5724809769467355108
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/5724809769467355108`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/10/8559220011280659385
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/10/8559220011280659385`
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
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security-controls/registers/vendors/8323509954175010540
  * Node Name: `http://host.docker.internal:5195/api/security-controls/registers/vendors/8323509954175010540`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/
  * Node Name: `http://host.docker.internal:5195/api/security/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/security/5992378356235283869
  * Node Name: `http://host.docker.internal:5195/api/security/5992378356235283869`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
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
* URL: http://host.docker.internal:5195/api/security/employees/1611911428323505374
  * Node Name: `http://host.docker.internal:5195/api/security/employees/1611911428323505374`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shifts/7412189101396123454
  * Node Name: `http://host.docker.internal:5195/api/shifts/7412189101396123454`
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
* URL: http://host.docker.internal:5195/api/shifts/employee/3951699165458266859
  * Node Name: `http://host.docker.internal:5195/api/shifts/employee/3951699165458266859`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shifts/roster%3Fstart=&days=7
  * Node Name: `http://host.docker.internal:5195/api/shifts/roster (days,start)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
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
* URL: http://host.docker.internal:5195/api/shopfloor/8081461267870633243
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/8081461267870633243`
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
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/canteen%3Fdate=date&meal=lunch
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/canteen (date,meal)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/canteen/8464035437172943476
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/canteen/8464035437172943476`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/canteen/month%3F=&month=10
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/canteen/month (month)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/canteen/month%3Fyear=http%253A%252F%252Fwww.google.com%252F&month=10
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/canteen/month (month,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/canteen/month%3Fyear=10&=
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/canteen/month (year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/incidents%3Fstatus=
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/incidents (status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/ppe%3Femployee_id=
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/ppe (employee_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/production
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/production`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/production%3Fdate=date&line_id=
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/production (date,line_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/production/1173778929592008750
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/production/1173778929592008750`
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
* URL: http://host.docker.internal:5195/api/shopfloor/skills/370383964409950490
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/skills/370383964409950490`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/skills/expiring%3Fdays=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/skills/expiring (days)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/skills/matrix%3Fline_id=
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/skills/matrix (line_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/shopfloor/staffing%3Fdate=&location_id=
  * Node Name: `http://host.docker.internal:5195/api/shopfloor/staffing (date,location_id)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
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
* URL: http://host.docker.internal:5195/api/sso/10/2900922744736817629
  * Node Name: `http://host.docker.internal:5195/api/sso/10/2900922744736817629`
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
* URL: http://host.docker.internal:5195/api/sso/10/start%3Fnext=ZTmsucSQKALgTYuCGppoJlaOarOWkThCsQRIoGnnBaHSMRuCHDxPPBAbclYYuiYuRfZByahyUQrHNIZZwfuIFCexaHATYSJyVSFgxcFJSQZwkkWislvuUowjgQIfusHjkcSZFXdganAnSNPQySBIxBmTAWUpULsIfnjGJLZimXUsOgAASccPtADdhkunEEkVOakrnXmkZvslVHGgJyoYZtsiTqErLZCrlOfYnPosdYnuKvMStMtxLWUdGDsQQLliOEkgQgGSrYCcYJKJwIhIPOrvnHFikuBcvkPRFBtiumJhINblcKyYeKjlTbZvhRoIdGWurJDlQwPZbmdWxKhPUdqWdTSGguejRDKOAluqdIcHMyJREESdRWWYLQvShjeBlehoBEeBpLGIeyXyRmdyqwOAkVeCQvhwWYLQqURcySwNTWZPbkMFaurkywRPhVPtQkwIJXqAwwJnbbwxEwhbfKCBSRRmBNGQVKPfFsZYNKLCyuPYgPWlBpsHYRsuoduJhdhTEVMpqIFhnAplrjnCApGnsMojWSPFYbVKulsyIeaUfRARaJumlxvlwXRlRTRZHrhHWCYevWTlIkRKHGKKPJsbsDKngRbIPdnwODeXfdMEVcVWOdUhEatskFDNqLyCPNARGqpWbyhXqCItIRRKSBUAdHXcGDgtZTtEAEYtYsJFevueZwfUOsAZHFCfnUIQABusGspncsunsjDlnlIIdtFLKTubrUdEZAQpKixlstCacDlQMweACkOlrWihHopQmhbxjfDLMGesiAGUbBThmdGwFYuLAfVnNMMAdtTyWHdgnVQlGHyTdBcwOTyicDelenjyVaPqFkJfaatJeELKZIjowWAqhNTDUDNDnTIrtdGyfgSpVnBeffnUfhbReqhYUUcaNbOdvEkPftQUOKTChdEeqiDWNcaVMwyYVbOkDSIkioEZjHItqMGrgxiGpYaXXKYqoXkyjZRrPIasdPPmUPaMOeNRkjvHtogvchQMoeFtCmIUmGIBINWxinZhWnRyAEasaNcpmUueDqXUenumMruTFfiEMdKkcuHceyPUDKdnkfvQFHpDapfbidGruCcpOLWZISpZONWPjgFZvwGfOZlEjmUVsNfdwwLfgbGPcBLKZfFouYEJDUWRISeZTbYakXsQrtvxNvfXvYRTLwbZdmibBjiZCTFZjotpdEdRBqEkYvcFTHMXyWmxREteLDYRDtKCQoYvDkLDHEVTiyKmFXnyvNYoGUdgciOabagtpFxuaZpGVGjgaibgjmiOaUmdyFuVPlCqSCttdSoJDSLJXelOrBCDRrDukhWllbLrNOnByxsuSBwmFalXuTnHGtFlhmHMedTdaTKtGwtVOrNfhKTOUrwJlcVqmNlVuqIKmDKjExQqRwjlOcWBEIGsgvGJweRoaXPAnGnlvmxDQaHcNtqEPoZTYpAAArGnaToRmmLNZntxeCTdpZRAayyrCdQHLMxHPZGAFFkJHlCcjrkjWVvtPdpGNRYPxFdVTmELRaANeqqTueWxEDZrAyTTfukpyDvWolmZhKlLLtMrKlOSADGDPRAHGKRMgUnLCIhVvMJaYkSqAdEfHGVtfDusgOHDQQhQfZvlPTvNETCFdNWRVdxwSyCoQjesjpFvIDWRaZqnYRQCRugxJtfKWDqHLusLDOprkcApEvAiAPJaTHolgrCnQfJmukIUWsXEGyaTyoSQZhBXQVgJrQNRDqlNRsQGjYWEIHbQjwQnBQZWfFUOqFMskIaLVoVQKebjHdcmIgQtMTMkMKWwjTRnQDVtbyItakBjldcNbNEIZbxFTTcRfVlnBGvAZQPDQfBvLmPXhKvhuKTjEJbBrjqOrsxpcGGerxCMKCxpRJyYbhvgMPIcHIXIrntHSZVMTpItsWvLLNQDmskoiqgfdfotUhpERHlZHjpOalCqvIumLrDGbngpIOGssrwBJbpikBTrUcPjvyCACZBguiVjYQACSSjKBDdmLbRjGgFbfgKOQqNxkYQxFKRNnUnSSSGthGhjUOLliKOYviGpmeIDMYYUcFRPIagRwTpBADFxUrqDsMZZljevdEQlpyvOrGhxfoTnRQmmhYJrcPPZvGWG&redirect_uri=
  * Node Name: `http://host.docker.internal:5195/api/sso/10/start (next,redirect_uri)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/sso/5312644503299801537
  * Node Name: `http://host.docker.internal:5195/api/sso/5312644503299801537`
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
* URL: http://host.docker.internal:5195/api/sso/admin/2876622487593089925
  * Node Name: `http://host.docker.internal:5195/api/sso/admin/2876622487593089925`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/sso/callback%3Fcode=&state=Oklahoma&error=&error_description=
  * Node Name: `http://host.docker.internal:5195/api/sso/callback (code,error,error_description,state)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `400`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/sso/callback%3Fcode=&state=KTxGYmpjAGFjeiZGaXcdVblrLaQQmQiLnjIuMSuMbfKYRLQmLplOmjpsuDGJrXpZGeLTMEWVjmkbJfOCLxpREKljQBSqbmaKsDaNMZOtmVTVOKCpBnPHLDdIOIgMmCFIriJGAFlicMAyVgSjwLkaLFpLeToHecogRhvXKoCCeJwPmgnmrdpUxpubFRsGndFFWVAkFfgKaRWZyCGDJwVdVmlvXYBuIwZAgqItGMrZrnoZLmQNITgBwxtZUvSkODmnwCFnXQUHiuuiXAJFRWucmgWXKBEBRtIZIxPHqiwMoYaWAuqfbnVhuXBCHupXINPPyyVXAPFopljDBfjaNrMXZMTisJbjyIfVZPjfcLqrWHpKLQymmrcjCYoRMyfFtAJIwOMyyKsbVjbdMBQCoXvMOStfDFeoQVdahRpogXyMyCTVQdflQtJKPmAYstgoPHCkTnQsaossDSiiIGeqWkrRbHdxsKIhKhcrbXqUtQbBZrmBTVUZuMIlTuWPOrIktRZVeNGrYjNIfyCAuZkdgUffAoRLHseYKTMTiVgVJWUFhqTndqditbsHMBYQXQccSAAkwrpUoWiTMWRasofZgxgvApPQTsWmqcvIBrNUjTvsFdtoPqKiEwCWpuuKcdSeRdRakZNEtjkuLYFTJyFBWXjKZfXYTemBnPWbuOvmQBIYfyBnFUeFssXAFkXaSEibveDadcGcQFeqICBNGyCerPMDsyfGNbOjPZKGpsdJyKYhJyrgQyloLwJTxQsFOHfkxYgSHFZJMPvfvprrkwhoWBnapNgYZvhxkdGwybYQEThmQFquRhPvVLNAJJIqpGBCYJHoecHeMSUafbXCIZdcrREGmymOgmbFGKLSjEkNnicMErosasbVkGtWtKFhNhcFecGIZZgVWNgnHTkZSJAPNkoqffSCSliISAviyaLTDLHmVRmLRJpnOHvVyOhZTNcscFwFUnwBuqHQMbWaZMSWgRndlKYcJRPpDbalxSPFNfOrfuSBqaxKJgEwVoBbGYtLadmNAtJPGpkwTHVYpjdqyLHdjQDXVojALXLTPVtUStIwYaOEFmBDbXVWVPYxOFaqTxvUDAkpDjnIGfOjoJwsVCjiVGjMQGyceYcwhndSnAoQyDpubiRPiqSftVxIEtNxMDeZlZZaoCQZDswVmHTPjxYrPrhnJPyWaqrBwPogsYtAbFwaxuWjhbaPLgLInONUMtqVqaPuSMIBhSCXWAaHJxtqsLxdPwJwilrkuKlQLMPoyGRujialMbSOOFLcBTmEdhXgFAfNnbXHFfBBdTsFuqdTucKKQelTHTJUVIiUSyMbZjCQmguLsAstxfOOMCQuUrjvgrGaKxlkWqKNgtupiUTbjwUNMkwqaXUTKJmywUefkSxaGUHKZXktJLooncIoRtcxAhVBHCWjuERbowmASxAedqMjPpNUqFXterXGHRyVweHySZhOBpvlfyQEpofPenyQleYrtDonWEnvUlAIRvEveuWLTgMCXwsbimgmSFYUODRpohovKbcnOxNbOenYZxFDMfRjBgKLDcusFnBQrITAwFUbADESYaCHaTekUCOEPuQoHwbEKVmhrhVHfdcnoncmjcryKmWySXACTvMXxnqLQnwntAoqpwdnuOejclMINLGocCBPMmvWvEWCcKFQdykyoWvFKYZKXyWJonyTDfdOWsgokRbGAjoqUsAlELmwtpYCPDvpQjbllOvUNapBOADnpLNALTjMuqgNUrGLJZAcLqUfZMHujDVYMLEXfHytBnMPMhPoUIZgFNYeoYkgTlYGBSoCNwHqUHVCiHmqZcOkLEIXboMiBxVPMtLZAAPYKSBbBMchqMcyGUGwgHxNumeLNyOdBsWDDGRNoNHJhHPdvyVqkjgJwjxFTEAibMGvKxBEurpskDjSJLMxNopdbYlUjaYWnBqvjSmtlTeOIZjgUMRNLpxWnDRoGDNHVdtOoaaAXAFMQdYuxgJEAEqcJAJdfeWAhNLJIsmeRMSdcGVgHxyXnYZPyLSkbTkAvfuaVeWbZCqcRdsuATUXGwIFgBAsbCyppYFGvaOixguLITtImMtfnViuGUtNUsiniILbgnrYDxUbdRou&error=&error_description=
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
* URL: http://host.docker.internal:5195/api/surveys/10%3Flang=en
  * Node Name: `http://host.docker.internal:5195/api/surveys/10 (lang)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/surveys/3282110697638879774
  * Node Name: `http://host.docker.internal:5195/api/surveys/3282110697638879774`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/surveys/admin/10
  * Node Name: `http://host.docker.internal:5195/api/surveys/admin/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/surveys/admin/10/5316792611350448234
  * Node Name: `http://host.docker.internal:5195/api/surveys/admin/10/5316792611350448234`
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
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/surveys/admin/10/results
  * Node Name: `http://host.docker.internal:5195/api/surveys/admin/10/results`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/surveys/admin/4320940468482729099
  * Node Name: `http://host.docker.internal:5195/api/surveys/admin/4320940468482729099`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/surveys/me/855855594537201654
  * Node Name: `http://host.docker.internal:5195/api/surveys/me/855855594537201654`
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
* URL: http://host.docker.internal:5195/api/system/2825737130963534744
  * Node Name: `http://host.docker.internal:5195/api/system/2825737130963534744`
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
* URL: http://host.docker.internal:5195/api/system/audit%3Flimit=200
  * Node Name: `http://host.docker.internal:5195/api/system/audit (limit)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/companies
  * Node Name: `http://host.docker.internal:5195/api/system/companies`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/countries
  * Node Name: `http://host.docker.internal:5195/api/system/countries`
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
* URL: http://host.docker.internal:5195/api/system/me
  * Node Name: `http://host.docker.internal:5195/api/system/me`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/system/roots
  * Node Name: `http://host.docker.internal:5195/api/system/roots`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tasks%3Femployee_id=&status=
  * Node Name: `http://host.docker.internal:5195/api/tasks (employee_id,status)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tasks/9032538630214257934
  * Node Name: `http://host.docker.internal:5195/api/tasks/9032538630214257934`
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
* URL: http://host.docker.internal:5195/api/tax/24q.csv%3Fquarter=10&fy=
  * Node Name: `http://host.docker.internal:5195/api/tax/24q.csv (fy,quarter)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/7650092683463600637
  * Node Name: `http://host.docker.internal:5195/api/tax/7650092683463600637`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/certificates
  * Node Name: `http://host.docker.internal:5195/api/tax/certificates`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/certificates%3Ftax_year=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/tax/certificates (tax_year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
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
* URL: http://host.docker.internal:5195/api/tax/certificates/10/2691332334340127443
  * Node Name: `http://host.docker.internal:5195/api/tax/certificates/10/2691332334340127443`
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
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/certificates/7488373658718074340
  * Node Name: `http://host.docker.internal:5195/api/tax/certificates/7488373658718074340`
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
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/declarations%3Ffy=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/tax/declarations (fy)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/declarations/2814808269223205662
  * Node Name: `http://host.docker.internal:5195/api/tax/declarations/2814808269223205662`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/me%3Ffy=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/tax/me (fy)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/me/4627416513498401476
  * Node Name: `http://host.docker.internal:5195/api/tax/me/4627416513498401476`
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
* URL: http://host.docker.internal:5195/api/tax/me/certificates/10/2535026922361087560
  * Node Name: `http://host.docker.internal:5195/api/tax/me/certificates/10/2535026922361087560`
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
* URL: http://host.docker.internal:5195/api/tax/me/certificates/5827000601168473243
  * Node Name: `http://host.docker.internal:5195/api/tax/me/certificates/5827000601168473243`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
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
* URL: http://host.docker.internal:5195/api/tax/proofs/10/1938674298764086154
  * Node Name: `http://host.docker.internal:5195/api/tax/proofs/10/1938674298764086154`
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
* URL: http://host.docker.internal:5195/api/tax/proofs/3451344370984142653
  * Node Name: `http://host.docker.internal:5195/api/tax/proofs/3451344370984142653`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/rules%3Ffy=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/tax/rules (fy)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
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
* URL: http://host.docker.internal:5195/api/tax/statement/10.pdf%3Ffy=http%253A%252F%252Fwww.google.com%252F
  * Node Name: `http://host.docker.internal:5195/api/tax/statement/10.pdf (fy)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/tax/statement/5507707085267484356
  * Node Name: `http://host.docker.internal:5195/api/tax/statement/5507707085267484356`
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
* URL: http://host.docker.internal:5195/api/team/484544425996408603
  * Node Name: `http://host.docker.internal:5195/api/team/484544425996408603`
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
  * Evidence: `422`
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
* URL: http://host.docker.internal:5195/api/team/leaves/1933371230627633578
  * Node Name: `http://host.docker.internal:5195/api/team/leaves/1933371230627633578`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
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
* URL: http://host.docker.internal:5195/api/team/member/48713412638052185
  * Node Name: `http://host.docker.internal:5195/api/team/member/48713412638052185`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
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
* URL: http://host.docker.internal:5195/api/timeguard/5093438941885763328
  * Node Name: `http://host.docker.internal:5195/api/timeguard/5093438941885763328`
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
  * Evidence: `422`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/timesheets%3Fyear=10&month=10&location_id=&department=&page=&size=50&q=
  * Node Name: `http://host.docker.internal:5195/api/timesheets (department,location_id,month,page,q,size,year)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `422`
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
* URL: http://host.docker.internal:5195/api/v1/6484457173596830365
  * Node Name: `http://host.docker.internal:5195/api/v1/6484457173596830365`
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
* URL: http://host.docker.internal:5195/api/v1/employees%3Finclude_inactive=false&limit=100&offset=0
  * Node Name: `http://host.docker.internal:5195/api/v1/employees (include_inactive,limit,offset)`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `401`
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
* URL: http://host.docker.internal:5195/api/vault/723537585286559625
  * Node Name: `http://host.docker.internal:5195/api/vault/723537585286559625`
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
* URL: http://host.docker.internal:5195/api/vault/documents/10/5193810620427307083
  * Node Name: `http://host.docker.internal:5195/api/vault/documents/10/5193810620427307083`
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
* URL: http://host.docker.internal:5195/api/vault/documents/7905789999214121945
  * Node Name: `http://host.docker.internal:5195/api/vault/documents/7905789999214121945`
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
* URL: http://host.docker.internal:5195/api/vault/employees/3457230477281735626
  * Node Name: `http://host.docker.internal:5195/api/vault/employees/3457230477281735626`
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
* URL: http://host.docker.internal:5195/api/vault/policies/10/8696789716463920041
  * Node Name: `http://host.docker.internal:5195/api/vault/policies/10/8696789716463920041`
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
* URL: http://host.docker.internal:5195/api/vault/policies/4525646567602223195
  * Node Name: `http://host.docker.internal:5195/api/vault/policies/4525646567602223195`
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
* URL: http://host.docker.internal:5195/api/vault/preboarding/517778929337776779
  * Node Name: `http://host.docker.internal:5195/api/vault/preboarding/517778929337776779`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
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
* URL: http://host.docker.internal:5195/api/workflow/2838904138362854197
  * Node Name: `http://host.docker.internal:5195/api/workflow/2838904138362854197`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/workflow/automations/10
  * Node Name: `http://host.docker.internal:5195/api/workflow/automations/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/workflow/automations/10/2867678576061620279
  * Node Name: `http://host.docker.internal:5195/api/workflow/automations/10/2867678576061620279`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/workflow/automations/5417334252955459660
  * Node Name: `http://host.docker.internal:5195/api/workflow/automations/5417334252955459660`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `405`
  * Other Info: ``
* URL: http://host.docker.internal:5195/iclock/
  * Node Name: `http://host.docker.internal:5195/iclock/`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `404`
  * Other Info: ``
* URL: http://host.docker.internal:5195/iclock/8971699873083140132
  * Node Name: `http://host.docker.internal:5195/iclock/8971699873083140132`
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


Instances: 1051

### Solution



### Reference



#### CWE Id: [ 388 ](https://cwe.mitre.org/data/definitions/388.html)


#### WASC Id: 20

#### Source ID: 4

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

* URL: http://host.docker.internal:5195/api/attendance/punch-state
  * Node Name: `http://host.docker.internal:5195/api/attendance/punch-state`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `authorization:`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/platform-config
  * Node Name: `http://host.docker.internal:5195/api/auth/platform-config`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `authorization:`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/auth/signup-config
  * Node Name: `http://host.docker.internal:5195/api/auth/signup-config`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `authorization:`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/employees/10
  * Node Name: `http://host.docker.internal:5195/api/employees/10`
  * Method: `GET`
  * Parameter: ``
  * Attack: ``
  * Evidence: `authorization:`
  * Other Info: ``
* URL: http://host.docker.internal:5195/api/employees/pick%3Fq=&ids=&include_inactive=false&roles=&with_phone=false&limit=20&all=false
  * Node Name: `http://host.docker.internal:5195/api/employees/pick (all,ids,include_inactive,limit,q,roles,with_phone)`
  * Method: `GET`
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


