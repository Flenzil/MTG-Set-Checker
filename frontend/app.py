from flask import Flask, render_template, request
import os
import src.mtg_set_checker

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

app = Flask(__name__, template_folder=os.path.join(BASE_DIR, 'templates'))
app.debug = True

@app.route('/', methods=['GET','POST'])
def index():
    sets = src.mtg_set_checker.get_sets()


    if request.method == 'POST':
        mtg_set = request.form.getlist('set')
        cards = src.mtg_set_checker.get_cards(mtg_set)
    else:
        mtg_set = sets[0]['code']
        cards = {'': ''}

    return render_template('base.html', dropdown=mtg_set, cards=cards, sets=sets)

if __name__ == '__main__':
    app.run(debug=True)
