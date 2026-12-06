import requests 
org_name="Oddargen"
results=[]
async def get_oddargen_repos():
    base_url=f'https://api.github.com/orgs/{org_name}/repos'
    res=requests.get(url=base_url)
    req=res.json()
    for i in req:
        results.append(
            {
                "base-url":i["html_url"],
                "issues":i["open_issues_count"],
                "stars":i["stargazers_count"],
                "license":i["license"],
                "visibility":i["visibility"],

            }
        )
    return results