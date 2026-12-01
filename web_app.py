import tempfile
from flask import Flask, request, flash, Response, redirect, url_for, render_template_string, session, send_file, abort
from Create_Schedule import main, fetch_data

import os 
import json
from pathlib import Path
import pandas as pd

UPLOAD_FOLDER = '/uploaded_data'
ALLOWED_TEAM_EXTENSIONS = {'csv','xlsx'}

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ['FLASK_SECRET_KEY']

START_PAGE = """
<!doctype html>
<title>Planning Center Scheduler</title>
<h1>Planning Center Scheduler</h1>
<form action = '{{url_for('index')}}' method = 'post' enctype = 'multipart/form-data'>
    <p>Upload Teams list</p>
    <input 
        type = 'file' 
        name = 'Teams_list' 
        id = 'Teams_list' 
        accept = '.csv,.xlsx' 
        required>
    <p>Upload config json</p>
    <input 
        type = 'file' 
        name = 'config_file' 
        id = 'config_file' 
        accept = '.json' 
        required>
    <button type = 'submit'>Upload Config and Teams File</button>
</form>


{%if settings %}
    <form action = '{{url_for('generate') }}' method = 'post'>
        <div>
            <label>PERIOD START</label>
            <input type = 'date' name = 'PERIOD_START' value = '{{settings['PERIOD_START']}}' required>
        </div>
        <div>
            <label>PERIOD END</label>
            <input type = 'date' name = 'PERIOD_END' value = '{{settings['PERIOD_END']}}' required>
        </div>
        <div>
            <label>Priority Penalty</label>
            <input type = 'number' name = 'priority_penalty' value = '{{settings['priority_penalty']}}' required>
        </div>
        <div>
            <label>Preference Penalty</label>
            <input type = 'number' name = 'preference_violation_penalty' value = '{{settings['preference_violation_penalty']}}' required>
        </div>
        <div>
            <label>Overuse Penalty</label>
            <input type = 'number' name = 'OVERUSE_PENALTY' value = '{{settings['OVERUSE_PENALTY']}}' required>
        </div>
        <div>
            <label>Repeated Use Penalty</label>
            <input type = 'number' name = 'REPEATED_USE_PENALTY' value = '{{settings['REPEATED_USE_PENALTY']}}' required>
        </div>
        <div>
            <label>Rest Period</label>
            <input type = 'number' name = 'rest_period' value = '{{settings['rest_period']}}' required>
        </div>
        <div>
            <label>Team Specific Penalty</label>
            <input type = 'number' name = 'team_specific_penalty' value = '{{settings['team_specific_penalty']}}' required>
        </div>
        <div>
            <label>Team Youth Week Offset</label>
            <input type = 'number' name = 'youth_week_offset' value = '{{settings['youth_week_offset']}}' required>
        </div>

        <button type = 'submit'> Generate Schedule </button>
    </form>
{% endif %}

{% if message %}
    <p>{{message}}</p>
{% endif %}

{% if table %}
    <h2>Schedule Table Preview</h2>
    <p>Penalty Score {{score}}</p>
    {{table | safe}}

    <p>
        <a href="{{url_for('download', file_type='schedule')}}">Download Schedule</a>
        <a href="{{url_for('download', file_type='config')}}">Download updated config</a>
    </p>
{% endif %}
"""

def read_teams_file(uploaded_file):
    if uploaded_file is None or uploaded_file.filename == '':
        raise ValueError('Invalid or Missing Teams File')

    extension = uploaded_file.filename.rsplit('.')[-1].lower()
    if extension not in ALLOWED_TEAM_EXTENSIONS:
        raise ValueError('Invalid Teams File type - use csv or xlsx extensions')

    try:
        if extension == 'csv':
            team = pd.read_csv(uploaded_file)
        else :
            team = pd.read_excel(uploaded_file)
    except Exception as error:
        raise ValueError('Could not read Teams file. Check if valid spreadsheet')

    required_columns = {'Team_Name','Position','Full_Name','Priority'}

    missing_columns = required_columns - set(team.columns)

    if len(missing_columns) > 0:
        raise ValueError(f'The following columns are missing or mispelled: {missing_columns}')

    if team.empty:
        raise ValueError('This Teams spreadsheet was empty')

    return team


def read_config_file(uploaded_file):
    if uploaded_file is None or uploaded_file.filename == '':
        raise ValueError('Invalid or Missing Config File')

    extension = uploaded_file.filename.rsplit('.')[-1].lower()
    if extension != 'json':
        raise ValueError('Invalid Config File type - need to be json')

    try:
        config_data = json.load(uploaded_file)
    except Exception as error:
        raise ValueError('Could not read Config file. Check if valid')

    required_keys = {'OVERUSE_PENALTY', 'PERIOD_START', 'SECRET', 'youth_week_offset', 'Updated_Teams_List', 
                     'team_specific_penalty', 'REPEATED_USE_PENALTY', 'priority_penalty', 'preference_violation_penalty', 
                     'APP_ID', 'weekly_slots', 'rest_period', 'PERIOD_END'}

    missing_keys = required_keys - set(config_data.keys())

    if len(missing_keys) > 0:
        raise ValueError(f'The following columns are missing or mispelled: {missing_keys}')

    if not config_data:
        raise ValueError('This spreadsheet was empty')
    return config_data

def save_inputs(config, teams):
    parent_folder = Path(app.instance_path)/'uploads'
    parent_folder.mkdir(parents=True, exist_ok=True)

    working_folder = Path(tempfile.mkdtemp(dir=parent_folder))
    with (working_folder/'config.json').open('w',encoding='utf-8') as file:
        json.dump(config, file, indent=2)

    teams.to_csv(working_folder/'teams.csv', index = False)

    return working_folder.name


@app.route('/', methods = ['GET','POST'])    
def index():
    message = None
    score = None
    table = None
    settings = None
    config = None
    if request.method == 'POST':
        teams_file = request.files.get('Teams_list')
        team_file_data = read_teams_file(teams_file)

        config_file = request.files.get('config_file')
        config = read_config_file(config_file)

        # planning_center_data = fetch_data(config, team_file_data)
        # schedule, score = main(config, planning_center_data)

        # table = schedule.to_html(escape = True)
        folder_id = save_inputs(config, team_file_data)
        session['folder_id'] = folder_id

    return render_template_string(START_PAGE, message = message, settings = config)

@app.route('/generate', methods = ['POST'])
def generate():
    folder_id = session.get('folder_id')

    if not folder_id:
        return 'Missing teams and/or config', 400

    working_folder = Path(app.instance_path)/'uploads'/folder_id

    if not working_folder.is_dir():
        return 'Your session has expired', 400 

    with Path(working_folder/'config.json').open('r',encoding = 'utf-8') as file:
        config = json.load(file)

    teams = pd.read_csv(working_folder/'teams.csv')

    config['PERIOD_START'] = request.form.get('PERIOD_START')
    config['PERIOD_END'] = request.form.get('PERIOD_END')
    config['priority_penalty'] = int(request.form.get('priority_penalty'))
    config['preference_violation_penalty'] = int(request.form.get('preference_violation_penalty'))
    config['OVERUSE_PENALTY'] = int(request.form.get('OVERUSE_PENALTY'))
    config['REPEATED_USE_PENALTY'] = int(request.form.get('REPEATED_USE_PENALTY'))
    config['rest_period'] = int(request.form.get('rest_period'))
    config['team_specific_penalty'] = int(request.form.get('team_specific_penalty'))
    config['youth_week_offset'] = int(request.form.get('youth_week_offset'))

    planning_center_data = fetch_data(config, teams)
    schedule, score = main(config, planning_center_data)
    table = schedule.to_html(escape = True)

    schedule.to_csv(working_folder/'schedule.csv')
    with Path(working_folder/'generated_config.json').open('w', encoding= 'utf-8') as file:
        json.dump(config, file, indent=2)

    return render_template_string(START_PAGE, table = table, settings = config, score = score, message = 'Schedule Generated')

@app.route('/download/<file_type>')
def download(file_type):
    filenames = {
        'schedule': 'schedule.csv',
        'config': 'generated_config.json'}

    if file_type not in filenames:
        abort(404)

    folder_id = session.get('folder_id')

    file_path = (Path(app.instance_path)/'uploads'/folder_id/filenames[file_type])
    return send_file(file_path, as_attachment=True, download_name=('config.json' if file_type == 'config' else 'schedule.csv'),)