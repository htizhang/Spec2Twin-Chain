class InputsConfig:

    model = 2

    if model == 2:
        Binterval = 12.42
        Bsize = 1.0
        Blimit = 8000000
        Bdelay = 6.0
        Breward = 2.0

        hasTrans = True
        Ttechnique = 'Light'
        Tn = 20.0
        Tdelay = 3.0
        Tsize = 0.000546

        hasUncles = True
        Buncles = 2
        Ugenerations = 7
        Ureward = 0.0
        UIreward = 0.0625

        Nn = 3
        NODES = []
        from Models.Ethereum.Node import Node
        NODES = [
        Node(id=0, hashPower=50.0),
        Node(id=1, hashPower=20.0),
        Node(id=2, hashPower=30.0)
        ]

        simTime = 500
        Runs = 1
